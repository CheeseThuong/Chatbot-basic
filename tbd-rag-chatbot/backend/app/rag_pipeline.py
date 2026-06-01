# -*- coding: utf-8 -*-
"""
RAG Pipeline chính của TBD Chatbot - Phiên bản tối ưu hóa hiệu năng (Revision 5.2.1).

Luồng xử lý:
1. Nhận question + conversation_id
2. Đo thời gian bắt đầu
3. Kiểm tra Greeting Intent (Chào hỏi) -> trả về lời chào tĩnh
4. Kiểm tra FAQ Match (Đối sánh FAQ):
   - Khớp chính xác / tương đồng mạnh -> Fast path: trả về câu trả lời trực tiếp
   - Khớp từ khóa -> Thêm FAQ vào ngữ cảnh ưu tiên cao nhất, chạy tiếp ChromaDB + Gemini
5. Kiểm tra needs_query_rewrite() -> Chỉ gọi Gemini rewrite khi thực sự có tham chiếu ngữ cảnh
6. Kiểm tra cache (SHA-256) -> Trả về từ cache nếu khớp
7. Nhúng (embed) câu hỏi & Tìm kiếm tương tự trên ChromaDB (Top K=4)
8. Loại bỏ trùng lặp, sắp xếp theo priority, giới hạn độ dài context
9. Gọi Gemini sinh câu trả lời bằng asyncio.wait_for (Timeout 10s)
10. Lưu lịch sử, lưu cache, log thời gian xử lý và trả về phản hồi
"""

import logging
import time
import hashlib
import json
import asyncio
from pathlib import Path
from typing import Optional, Tuple

from app.config import settings
from app.conversation_store import conversation_store
from app.gemini_client import generate_answer, rewrite_query_with_history, embed_query
from app.vector_store import query_similar, get_collection

logger = logging.getLogger(__name__)

# Thông báo fallback tĩnh - không được sinh bởi Gemini
FALLBACK_MESSAGE = (
    "Xin lỗi, tôi chưa tìm thấy thông tin này trong cơ sở dữ liệu hiện tại của trường. "
    "Bạn vui lòng đặt lại câu hỏi cụ thể hơn hoặc liên hệ phòng tuyển sinh để được hỗ trợ chính xác nhất."
)

TIMEOUT_MESSAGE = (
    "Xin lỗi, hệ thống đang xử lý chậm. Bạn vui lòng thử lại hoặc đặt câu hỏi cụ thể hơn."
)

PROMPT_VERSION = "v5.2.1"

# --- Quản lý bộ nhớ FAQ ---
_faq_data = None
_faq_hash = None

def load_faq_data() -> Tuple[list, str]:
    """Tải và lưu FAQ trong bộ nhớ đệm, tự động reload nếu file thay đổi."""
    global _faq_data, _faq_hash
    path = settings.faq_file_path
    if not path.exists():
        return [], "no_faq_file"
    try:
        content = path.read_bytes()
        current_hash = hashlib.sha256(content).hexdigest()
        if _faq_data is None or _faq_hash != current_hash:
            _faq_data = json.loads(content.decode("utf-8"))
            _faq_hash = current_hash
            logger.info("Đã tải dữ liệu Curated FAQ: %d mục", len(_faq_data))
        return _faq_data, _faq_hash
    except Exception as e:
        logger.error("Lỗi khi tải curated_faq.json: %s", str(e))
        return [], "error"


# --- Bộ nhớ đệm Cache ---
class ResponseCache:
    """Bộ nhớ đệm in-memory lưu trữ phản hồi với TTL 10 phút, sử dụng khóa SHA-256."""
    def __init__(self, ttl_seconds: int = 600):
        self.cache = {}
        self.ttl = ttl_seconds

    def get_key(self, query: str, db_count: int, faq_hash: str, model_id: str, prompt_version: str) -> str:
        normalized = query.strip().lower()
        raw_key = f"{normalized}|{db_count}|{faq_hash}|{model_id}|{prompt_version}"
        return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()

    def get(self, query: str, db_count: int, faq_hash: str, model_id: str, prompt_version: str) -> Optional[dict]:
        key = self.get_key(query, db_count, faq_hash, model_id, prompt_version)
        if key in self.cache:
            val, expiry = self.cache[key]
            if time.time() < expiry:
                return val
            else:
                del self.cache[key]
        return None

    def set(self, query: str, db_count: int, faq_hash: str, model_id: str, prompt_version: str, value: dict) -> None:
        key = self.get_key(query, db_count, faq_hash, model_id, prompt_version)
        self.cache[key] = (value, time.time() + self.ttl)

    def clear(self) -> None:
        self.cache.clear()

response_cache = ResponseCache()


# --- Các hàm bổ trợ xử lý ngôn ngữ ---
def normalize_vietnamese_text(text: str) -> str:
    """Chuẩn hóa văn bản tiếng Việt để so khớp (viết thường, bỏ dấu câu, chuẩn khoảng trắng)."""
    import re
    t = text.lower().strip()
    t = re.sub(r"[.,\/#!$%\^&\*;:{}=\-_`~()?]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t

def get_jaccard_similarity(str1: str, str2: str) -> float:
    """Tính độ tương đồng Jaccard giữa hai chuỗi từ khóa."""
    words1 = set(str1.split())
    words2 = set(str2.split())
    if not words1 or not words2:
        return 0.0
    intersection = words1.intersection(words2)
    union = words1.union(words2)
    return len(intersection) / len(union)

def needs_query_rewrite(question: str, conversation_history: list[dict]) -> bool:
    """
    Chỉ viết lại câu hỏi khi:
    1. Có lịch sử hội thoại trước đó.
    2. Câu hỏi phụ thuộc rõ ràng vào ngữ cảnh cũ (chứa từ khóa chỉ định/đại từ chỉ định).
    """
    if not conversation_history:
        return False

    q_lower = question.lower()
    indicators = [
        "ngành đó", "ngành này", "học phí đó", "chương trình này", "cái đó", "cái này",
        "nó", "vậy còn", "thế còn", "còn cái này", "ở đó", "ở đây"
    ]
    for ind in indicators:
        if ind in q_lower:
            return True
    return False

def _is_greeting(q: str) -> bool:
    """Kiểm tra xem câu hỏi có phải là lời chào đơn giản hay không."""
    q_norm = normalize_vietnamese_text(q)
    greetings = {"xin chào", "chào", "hello", "hi", "chào bạn", "xin chao", "chao", "chao ban"}
    return q_norm in greetings

def _build_source_list(chunks: list[dict]) -> list[dict]:
    """Chuyển đổi danh sách chunk thành danh sách nguồn theo đúng API schema."""
    sources = []
    seen = set()
    for chunk in chunks:
        meta = chunk.get("metadata", {})
        source_url = meta.get("source", "")
        # Dùng khóa source + snippet đầu để dedup
        snippet = chunk.get("content", "")[:200]
        dedup_key = f"{source_url}|{snippet[:30]}"
        if dedup_key in seen:
            continue
        seen.add(dedup_key)

        sources.append({
            "title": meta.get("title", source_url),
            "source": source_url,
            "source_type": meta.get("source_type", "official_website"),
            "snippet": snippet,
            "distance": chunk.get("distance", 0.0),
            "original_url": meta.get("original_url") or (source_url if meta.get("source_type") == "official_website" else None),
            "local_path": meta.get("local_path") or None
        })
    return sources

def _filter_relevant_chunks(chunks: list[dict]) -> list[dict]:
    """Lọc các chunk có khoảng cách distance nhỏ hơn hoặc bằng ngưỡng thiết lập."""
    threshold = settings.RELEVANCE_DISTANCE_THRESHOLD
    relevant = [c for c in chunks if c.get("distance", 1.0) <= threshold]
    if chunks and not relevant:
        min_dist = min(c.get("distance", 1.0) for c in chunks)
        logger.warning(
            "Tất cả %d chunk vượt quá ngưỡng RELEVANCE_DISTANCE_THRESHOLD (%.2f). Min distance: %.4f",
            len(chunks), threshold, min_dist
        )
    return relevant

# --- Phân tích câu hỏi người dùng (Lightweight, rule-based) ---
def analyze_question(question: str, history: list[dict]) -> dict:
    """
    Phân tích câu hỏi của người dùng (lightweight, rule-based).
    Phân loại intent, xác định có cần rewrite, clarification hay không và chiến lược tìm kiếm.
    """
    q_norm = normalize_vietnamese_text(question)
    has_history = len(history) > 0
    
    # 1. Chào hỏi (Greeting)
    greetings = {"xin chào", "chào", "hello", "hi", "chào bạn", "xin chao", "chao", "chao ban"}
    if q_norm in greetings:
        return {
            "intent": "greeting",
            "needs_rewrite": False,
            "needs_clarification": False,
            "search_strategy": "faq_first",
            "reason": "Câu hỏi chào hỏi xã giao"
        }
        
    # 2. Ngoài phạm vi tuyển sinh (Out of scope)
    out_of_scope_keywords = {
        "nấu phở", "nấu ăn", "phở bò", "công thức nấu", "luộc trứng", "món ăn",
        "thời tiết", "dự báo thời tiết", "ca sĩ", "bài hát", "phim ảnh", "bóng đá",
        "game", "chơi game", "công thức làm", "mua sắm", "lập trình game",
        "tình yêu", "tâm sự", "chế tạo", "xe máy", "ô tô", "mỹ phẩm", "quần áo",
        "ẩm thực", "nhà hàng tiệc cưới", "bán hàng online"
    }
    is_out_of_scope = any(kw in q_norm for kw in out_of_scope_keywords)
    if is_out_of_scope:
        return {
            "intent": "out_of_scope",
            "needs_rewrite": False,
            "needs_clarification": False,
            "search_strategy": "fallback",
            "reason": "Câu hỏi ngoài phạm vi tuyển sinh"
        }
        
    # 3. Phân biệt câu hỏi nối tiếp (Follow-up)
    follow_up_indicators = [
        "ngành đó", "ngành này", "học phí đó", "chương trình này", "cái đó", "cái này",
        "nó", "vậy còn", "thế còn", "còn cái này", "ở đó", "ở đây", "ngành đó thì sao",
        "còn ngành đó", "ngành này học phí"
    ]
    is_follow_up_phrase = any(normalize_vietnamese_text(ind) in q_norm for ind in follow_up_indicators)
    
    # 4. Kiểm tra sự cần thiết phải làm rõ thông tin (Clarification)
    tuition_keywords = ["học phí", "tiền học", "kinh phí", "chi phí học", "nộp học", "nộp tiền", "hoc phi", "tien hoc"]
    has_tuition_kw = any(tw in q_norm for tw in tuition_keywords)
    
    majors_keywords = [
        "cntt", "công nghệ thông tin", "quản trị", "kinh doanh", "ngôn ngữ", "luật", 
        "đông phương", "tài chính", "ngân hàng", "kế toán", "du lịch", "nhà hàng", 
        "khách sạn", "thiết kế", "đồ họa", "truyền thông", "marketing", "truyền thông đa phương tiện",
        "công nghệ thông tin", "quan tri", "kinh doanh", "ngon ngu", "luat", "dong phuong",
        "tai chinh", "ngan hang", "ke toan", "du lich", "nha hang", "khach san", "thiet ke",
        "do hoa", "truyen thong", "marketing"
    ]
    has_major_kw = any(mw in q_norm for mw in majors_keywords)
    
    if is_follow_up_phrase and not has_history:
        return {
            "intent": "unclear",
            "needs_rewrite": False,
            "needs_clarification": True,
            "search_strategy": "fallback",
            "reason": "Câu hỏi nối tiếp nhưng không có lịch sử hội thoại"
        }
        
    if has_tuition_kw and not has_major_kw and not has_history:
        return {
            "intent": "tuition",
            "needs_rewrite": False,
            "needs_clarification": True,
            "search_strategy": "fallback",
            "reason": "Hỏi học phí nhưng chưa rõ ngành học"
        }
        
    # 5. Phân loại các Intent khác
    if any(sw in q_norm for sw in ["học bổng", "hoc bong", "miễn giảm", "mien giam", "ưu đãi", "uu dai"]):
        intent = "scholarship"
    elif has_tuition_kw:
        intent = "tuition"
    elif any(pw in q_norm for pw in ["ngành", "chuyên ngành", "đào tạo", "học ngành gì", "nganh", "chuyen nganh", "dao tao"]):
        intent = "program"
    elif any(aw in q_norm for aw in ["xét tuyển", "tuyển sinh", "nộp hồ sơ", "đăng ký", "điểm chuẩn", "xet tuyen", "tuyen sinh", "nop ho so", "dang ky", "diem chuan", "phương thức xét", "phuong thuc xet"]):
        intent = "admission"
    elif any(cw in q_norm for cw in ["liên hệ", "sđt", "số điện thoại", "hotline", "email", "địa chỉ", "lien he", "so dien thoai", "dia chi", "phòng tuyển sinh", "phong tuyen sinh"]):
        intent = "contact"
    elif is_follow_up_phrase and has_history:
        intent = "follow_up"
    else:
        if len(q_norm.split()) < 3:
            intent = "unclear"
        else:
            intent = "admission"
            
    needs_rewrite = has_history and (intent == "follow_up" or is_follow_up_phrase)
    
    return {
        "intent": intent,
        "needs_rewrite": needs_rewrite,
        "needs_clarification": False,
        "search_strategy": "hybrid",
        "reason": f"Nhận diện intent '{intent}'"
    }

# --- Luồng xử lý RAG chính (Async) ---
async def run(question: str, conversation_id: Optional[str] = None) -> dict:
    """
    Chạy toàn bộ luồng RAG kết hợp các bước tối ưu hóa hiệu năng (Revision 5.2.1).
    """
    start_time = time.perf_counter()
    
    if not conversation_id or not conversation_store.exists(conversation_id):
        conversation_id = conversation_store.create_conversation()

    perf = {
        "total_ms": 0,
        "gemini_called": False,
        "rewrite_called": False,
        "faq_matched": False,
        "cache_hit": False,
        "embedding_ms": 0,
        "vector_search_ms": 0,
        "generation_ms": 0,
        "intent": "admission",
        "search_strategy": "hybrid"
    }

    history = conversation_store.get_history(conversation_id)

    # Bước A: Phân tích câu hỏi
    analysis = analyze_question(question, history)
    intent = analysis["intent"]
    needs_rewrite = analysis["needs_rewrite"]
    needs_clarification = analysis["needs_clarification"]
    search_strategy = analysis["search_strategy"]

    perf["intent"] = intent
    perf["search_strategy"] = search_strategy

    # Step 1: Greeting fast path
    if intent == "greeting":
        greeting_response = (
            "Xin chào, tôi là chatbot hỗ trợ tuyển sinh của Trường Đại học Thái Bình Dương. "
            "Bạn có thể hỏi tôi về ngành học, học phí, học bổng, phương thức xét tuyển hoặc thông tin liên hệ tuyển sinh."
        )
        conversation_store.add_message(conversation_id, "user", question)
        conversation_store.add_message(conversation_id, "assistant", greeting_response)
        
        perf["total_ms"] = int((time.perf_counter() - start_time) * 1000)
        logger.info(
            "Greeting intent detected | conversation: %s | total_ms: %d | no Gemini call",
            conversation_id[:8], perf["total_ms"]
        )
        return {
            "answer": greeting_response,
            "sources": [],
            "has_context": False,
            "retrieved_count": 0,
            "conversation_id": conversation_id,
            "answer_type": "greeting",
            "performance": perf
        }

    # Step 2: Clarification check
    if needs_clarification:
        if intent == "tuition":
            clarification_response = (
                "Bạn muốn hỏi học phí của ngành nào? "
                "Bạn có thể ghi rõ tên ngành, ví dụ: Công nghệ thông tin, Quản trị kinh doanh hoặc Ngôn ngữ Anh."
            )
        else:
            clarification_response = (
                "Bạn đang muốn hỏi về ngành nào? "
                "Vui lòng cho tôi biết tên ngành để tôi tra cứu chính xác hơn."
            )
            
        conversation_store.add_message(conversation_id, "user", question)
        conversation_store.add_message(conversation_id, "assistant", clarification_response)
        
        perf["total_ms"] = int((time.perf_counter() - start_time) * 1000)
        logger.info(
            "Clarification triggered | intent: %s | total_ms: %d | no Gemini call",
            intent, perf["total_ms"]
        )
        return {
            "answer": clarification_response,
            "sources": [],
            "has_context": False,
            "retrieved_count": 0,
            "conversation_id": conversation_id,
            "answer_type": "clarification",
            "performance": perf
        }

    # Step 2.5: Out of scope fast path
    if intent == "out_of_scope":
        conversation_store.add_message(conversation_id, "user", question)
        conversation_store.add_message(conversation_id, "assistant", FALLBACK_MESSAGE)
        
        perf["total_ms"] = int((time.perf_counter() - start_time) * 1000)
        logger.info(
            "Out of scope detected | total_ms: %d | no Gemini call",
            perf["total_ms"]
        )
        return {
            "answer": FALLBACK_MESSAGE,
            "sources": [],
            "has_context": False,
            "retrieved_count": 0,
            "conversation_id": conversation_id,
            "answer_type": "fallback",
            "performance": perf
        }

    # Tải dữ liệu FAQ
    faq_data, faq_hash = load_faq_data()
    try:
        db_count = get_collection().count()
    except Exception as e:
        logger.error("Lỗi khi kết nối/đếm ChromaDB collection: %s", str(e))
        db_count = -1

    # Step 3: FAQ direct answer (Fast Path)
    norm_q = normalize_vietnamese_text(question)
    direct_faq = None
    medium_faq = None

    for entry in faq_data:
        norm_faq_q = normalize_vietnamese_text(entry["question"])
        is_exact_q = (norm_q == norm_faq_q)
        is_exact_kw = any(norm_q == normalize_vietnamese_text(kw) for kw in entry.get("keywords", []))
        jaccard_score = get_jaccard_similarity(norm_q, norm_faq_q)
        
        if is_exact_q or is_exact_kw or jaccard_score >= 0.9:
            if entry.get("confidence") == "high" and entry.get("source_url") and entry.get("answer"):
                direct_faq = entry
                break
        elif any(normalize_vietnamese_text(kw) in norm_q for kw in entry.get("keywords", [])):
            medium_faq = entry

    if direct_faq:
        answer = direct_faq["answer"]
        sources = [{
            "title": direct_faq.get("source_title", "Câu hỏi thường gặp đã biên soạn"),
            "source": direct_faq["source_url"],
            "source_type": "curated_faq",
            "snippet": answer[:200],
            "distance": 0.0,
            "original_url": direct_faq["source_url"],
            "local_path": "data/raw/faq/curated_faq.json"
        }]
        conversation_store.add_message(conversation_id, "user", question)
        conversation_store.add_message(conversation_id, "assistant", answer)
        
        perf["faq_matched"] = True
        perf["total_ms"] = int((time.perf_counter() - start_time) * 1000)
        logger.info("FAQ direct answer: no Gemini call | total_ms: %d", perf["total_ms"])
        
        return {
            "answer": answer,
            "sources": sources,
            "has_context": True,
            "retrieved_count": 1,
            "conversation_id": conversation_id,
            "answer_type": "faq_direct",
            "performance": perf
        }

    # Step 4: Conditional query rewrite
    rewrite_start = time.perf_counter()
    if needs_rewrite:
        standalone_query = await asyncio.to_thread(rewrite_query_with_history, question, history)
        perf["rewrite_called"] = True
    else:
        standalone_query = question
    rewrite_time = (time.perf_counter() - rewrite_start) * 1000

    # Step 4.5: Check cache
    cache_start = time.perf_counter()
    cached_val = response_cache.get(
        query=standalone_query,
        db_count=db_count,
        faq_hash=faq_hash,
        model_id=settings.GEMINI_MODEL_ID,
        prompt_version=PROMPT_VERSION
    )
    if cached_val:
        perf["cache_hit"] = True
        conversation_store.add_message(conversation_id, "user", question)
        conversation_store.add_message(conversation_id, "assistant", cached_val["answer"])
        
        perf["total_ms"] = int((time.perf_counter() - start_time) * 1000)
        logger.info("Cache hit | total_ms: %d", perf["total_ms"])
        
        return {
            "answer": cached_val["answer"],
            "sources": cached_val["sources"],
            "has_context": cached_val["has_context"],
            "retrieved_count": cached_val["retrieved_count"],
            "conversation_id": conversation_id,
            "answer_type": cached_val["answer_type"],
            "performance": perf
        }
    cache_time = (time.perf_counter() - cache_start) * 1000

    # Step 5: Hybrid retrieval
    embed_start = time.perf_counter()
    retrieved_chunks = query_similar(
        question_text=standalone_query,
        n_results=settings.TOP_K_RESULTS
    )
    embed_time = (time.perf_counter() - embed_start) * 1000
    perf["embedding_ms"] = int(embed_time)
    perf["vector_search_ms"] = int((time.perf_counter() - embed_start) * 1000 - embed_time)

    relevant_chunks = _filter_relevant_chunks(retrieved_chunks)
    
    if medium_faq:
        faq_chunk = {
            "content": f"Câu hỏi thường gặp: {medium_faq['question']}\nTrả lời: {medium_faq['answer']}",
            "metadata": {
                "source": medium_faq.get("source_url", ""),
                "source_type": "curated_faq",
                "title": medium_faq.get("source_title", "Câu hỏi thường gặp đã biên soạn"),
                "section": "Curated FAQ",
                "ingested_at": medium_faq.get("last_verified", ""),
                "source_priority": 1 if medium_faq.get("source_url") else 3,
                "content_hash": hashlib.sha256(medium_faq["answer"].encode("utf-8")).hexdigest(),
                "local_path": "data/raw/faq/curated_faq.json",
                "original_url": medium_faq.get("source_url", "")
            },
            "distance": 0.0,
            "chunk_id": f"faq_{hashlib.sha256(medium_faq['question'].encode('utf-8')).hexdigest()[:10]}"
        }
        relevant_chunks.insert(0, faq_chunk)
        perf["faq_matched"] = True

    deduped_chunks = []
    seen_keys = set()
    for c in relevant_chunks:
        source_url = c["metadata"].get("source", "")
        content_hash = c["metadata"].get("content_hash", "") or hashlib.sha256(c["content"].encode("utf-8")).hexdigest()
        dedup_key = f"{source_url}|{content_hash}"
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)
        deduped_chunks.append(c)

    deduped_chunks.sort(key=lambda x: int(x["metadata"].get("source_priority", 3)))

    context_texts = []
    current_length = 0
    final_chunks = []
    for c in deduped_chunks:
        text = c["content"]
        if current_length + len(text) > 3000:
            if not context_texts:
                context_texts.append(text)
                final_chunks.append(c)
            break
        context_texts.append(text)
        final_chunks.append(c)
        current_length += len(text)

    # Step 6: Evidence check (Weak context) -> Fallback (no Gemini call)
    if not context_texts:
        conversation_store.add_message(conversation_id, "user", question)
        conversation_store.add_message(conversation_id, "assistant", FALLBACK_MESSAGE)
        
        perf["total_ms"] = int((time.perf_counter() - start_time) * 1000)
        logger.warning("No context fallback: no Gemini call | total_ms: %d", perf["total_ms"])
        
        return {
            "answer": FALLBACK_MESSAGE,
            "sources": [],
            "has_context": False,
            "retrieved_count": len(retrieved_chunks),
            "conversation_id": conversation_id,
            "answer_type": "fallback",
            "performance": perf
        }

    # Step 7: Gemini generation
    gen_start = time.perf_counter()
    sources = _build_source_list(final_chunks)
    has_context = True
    answer_type = "rag_generated"

    try:
        perf["gemini_called"] = True
        answer = await asyncio.wait_for(
            asyncio.to_thread(
                generate_answer,
                context_chunks=context_texts,
                question=question,
                standalone_query=standalone_query,
                conversation_history=history
            ),
            timeout=15.0
        )
    except Exception as e:
        is_timeout = isinstance(e, asyncio.TimeoutError)
        error_type_str = "timeout" if is_timeout else "lỗi kết nối/quota"
        logger.error("Lỗi khi gọi Gemini (%s): %s", error_type_str, str(e))
        perf["gemini_called"] = False
        
        # Chiến lược Fallback cục bộ thông minh (Resilient Intelligence)
        if medium_faq:
            logger.info("Fallback thành công: Sử dụng câu trả lời từ Curated FAQ")
            answer = medium_faq["answer"]
            answer_type = "faq_local_fallback"
            has_context = True
        elif final_chunks:
            logger.info("Fallback thành công: Sử dụng trích xuất trực tiếp từ CSDL vector")
            top_chunk = final_chunks[0]
            meta = top_chunk.get("metadata", {})
            source_url = meta.get("source") or meta.get("original_url") or "trang chủ"
            source_title = meta.get("title") or source_url
            
            # Trích dẫn trực tiếp thông tin từ tài liệu của trường
            answer = (
                "Hệ thống đang gặp sự cố kết nối AI (vượt quá giới hạn lượt gọi). "
                f"Dưới đây là thông tin chính thức được trích xuất từ tài liệu của trường ({source_title}):\n\n"
                f"{top_chunk['content']}\n\n"
                f"Bạn có thể tham khảo chi tiết tại: {source_url}"
            )
            answer_type = "local_db_fallback"
            has_context = True
        else:
            answer = TIMEOUT_MESSAGE if is_timeout else FALLBACK_MESSAGE
            sources = []
            has_context = False
            answer_type = "fallback"

    gen_time = (time.perf_counter() - gen_start) * 1000
    perf["generation_ms"] = int(gen_time)

    conversation_store.add_message(conversation_id, "user", question)
    conversation_store.add_message(conversation_id, "assistant", answer)

    if has_context and answer != TIMEOUT_MESSAGE and answer != FALLBACK_MESSAGE:
        cache_data = {
            "answer": answer,
            "sources": sources,
            "has_context": has_context,
            "retrieved_count": len(final_chunks),
            "answer_type": answer_type
        }
        response_cache.set(
            query=standalone_query,
            db_count=db_count,
            faq_hash=faq_hash,
            model_id=settings.GEMINI_MODEL_ID,
            prompt_version=PROMPT_VERSION,
            value=cache_data
        )

    perf["total_ms"] = int((time.perf_counter() - start_time) * 1000)
    
    logger.info(
        "Chat timing:\n"
        "  original_question: %s\n"
        "  standalone_query:  %s\n"
        "  intent:            %s\n"
        "  search_strategy:   %s\n"
        "  faq_matched:       %s\n"
        "  gemini_called:     %s\n"
        "  rewrite_called:    %s\n"
        "  cache_hit:         %s\n"
        "  embedding_ms:      %d\n"
        "  vector_search_ms:  %d\n"
        "  generation_ms:     %d\n"
        "  total_ms:          %d",
        question[:60],
        standalone_query[:60],
        perf["intent"],
        perf["search_strategy"],
        perf["faq_matched"],
        perf["gemini_called"],
        perf["rewrite_called"],
        perf["cache_hit"],
        perf["embedding_ms"],
        perf["vector_search_ms"],
        perf["generation_ms"],
        perf["total_ms"]
    )

    return {
        "answer": answer,
        "sources": sources,
        "has_context": has_context,
        "retrieved_count": len(final_chunks),
        "conversation_id": conversation_id,
        "answer_type": answer_type,
        "performance": perf
    }
