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
9. Gọi Gemini sinh câu trả lời bằng asyncio.wait_for (timeout cấu hình trong config.py)
10. Lưu lịch sử, lưu cache, log thời gian xử lý và trả về phản hồi
"""

import logging
import time
import hashlib
import json
import asyncio
import unicodedata
import re
from typing import Optional, Tuple

from app.config import settings
from app.conversation_store import conversation_store
from app.gemini_client import generate_answer, rewrite_query_with_history
from app.vector_store import query_similar_with_metrics, get_collection

logger = logging.getLogger(__name__)

# Thông báo fallback tĩnh - không được sinh bởi Gemini
FALLBACK_MESSAGE = (
    "Hiện tại dữ liệu mình có chưa đủ để trả lời đầy đủ nội dung này. "
    "Bạn có thể hỏi cụ thể hơn về nội dung cần tra cứu."
)

TIMEOUT_MESSAGE = (
    "Xin lỗi, hệ thống đang xử lý chậm. Bạn vui lòng thử lại hoặc đặt câu hỏi cụ thể hơn."
)

INCOMPLETE_ANSWER_FALLBACK = (
    "Hiện tại dữ liệu mình có chưa đủ để trả lời đầy đủ phần thông tin này. "
    "Bạn có thể hỏi cụ thể hơn về nội dung cần tra cứu."
)

PROMPT_VERSION = "v5.4.1"

# --- Quản lý bộ nhớ FAQ ---
_faq_data = None
_faq_hash = None

def load_faq_data() -> Tuple[list, str]:
    """Tải toàn bộ FAQ JSON trong thư mục FAQ, tự động reload nếu có file thay đổi."""
    global _faq_data, _faq_hash
    faq_dir = settings.faq_dir_path
    if not faq_dir.exists():
        return [], "no_faq_file"
    try:
        faq_files = sorted(faq_dir.glob("*.json"))
        if not faq_files:
            return [], "no_faq_file"

        hasher = hashlib.sha256()
        file_payloads = []
        for faq_file in faq_files:
            content = faq_file.read_bytes()
            hasher.update(faq_file.name.encode("utf-8"))
            hasher.update(content)
            file_payloads.append((faq_file, content))

        current_hash = hasher.hexdigest()
        if _faq_data is None or _faq_hash != current_hash:
            loaded = []
            for faq_file, content in file_payloads:
                data = json.loads(content.decode("utf-8"))
                if not isinstance(data, list):
                    logger.warning("Bỏ qua FAQ không phải dạng list: %s", faq_file.name)
                    continue
                for entry in data:
                    if isinstance(entry, dict) and entry.get("question") and entry.get("answer"):
                        entry.setdefault("local_path", f"data/raw/faq/{faq_file.name}")
                        loaded.append(entry)
                    else:
                        logger.warning("Bỏ qua FAQ thiếu question/answer trong %s", faq_file.name)
            _faq_data = loaded
            _faq_hash = current_hash
            logger.info("Đã tải dữ liệu FAQ cục bộ: %d mục từ %d file", len(_faq_data), len(faq_files))
        return _faq_data, _faq_hash
    except Exception as e:
        logger.error("Lỗi khi tải FAQ cục bộ: %s", str(e))
        return [], "error"


# --- Bộ nhớ đệm Cache ---
class ResponseCache:
    """Bộ nhớ đệm in-memory lưu trữ phản hồi với TTL 10 phút, sử dụng khóa SHA-256."""
    def __init__(self, ttl_seconds: int = 600):
        self.cache = {}
        self.ttl = ttl_seconds

    def get_key(
        self,
        query: str,
        db_count: int,
        faq_hash: str,
        model_id: str,
        prompt_version: str,
        history_fingerprint: str,
    ) -> str:
        normalized = query.strip().lower()
        raw_key = f"{normalized}|{db_count}|{faq_hash}|{model_id}|{prompt_version}|{history_fingerprint}"
        return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()

    def get(
        self,
        query: str,
        db_count: int,
        faq_hash: str,
        model_id: str,
        prompt_version: str,
        history_fingerprint: str,
    ) -> Optional[dict]:
        key = self.get_key(query, db_count, faq_hash, model_id, prompt_version, history_fingerprint)
        if key in self.cache:
            val, expiry = self.cache[key]
            if time.time() < expiry:
                return val
            else:
                del self.cache[key]
        return None

    def set(
        self,
        query: str,
        db_count: int,
        faq_hash: str,
        model_id: str,
        prompt_version: str,
        history_fingerprint: str,
        value: dict,
    ) -> None:
        key = self.get_key(query, db_count, faq_hash, model_id, prompt_version, history_fingerprint)
        self.cache[key] = (value, time.time() + self.ttl)

    def clear(self) -> None:
        self.cache.clear()

response_cache = ResponseCache()


# --- Các hàm bổ trợ xử lý ngôn ngữ ---
def _compact_answer_text(answer: str) -> str:
    """Chuan hoa khoang trang nhung van giu cau truc dong/paragraph."""
    if not answer:
        return ""
    normalized = answer.replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in normalized.split("\n")]
    compacted = "\n".join(lines)
    compacted = re.sub(r"\n{3,}", "\n\n", compacted)
    return compacted.strip()


def _looks_like_incomplete_answer(answer: str) -> bool:
    """Nhan dien cac cau tra loi bi cat ngang truoc khi tra ve frontend."""
    if not answer:
        return True

    stripped = answer.strip()
    if stripped.endswith(("...", "…", ":", ",", ";", "-", "–", "—")):
        return True

    last_line = stripped.splitlines()[-1].strip()
    last_line_without_end_punctuation = last_line.rstrip(".!?。")
    normalized_last_line = normalize_vietnamese_text(last_line_without_end_punctuation)
    dangling_suffixes = {
        "liên hệ với",
        "lien he voi",
        "liên hệ",
        "lien he",
        "phòng",
        "phong",
        "phòng tuyển sinh",
        "phong tuyen sinh",
        "bao gồm",
        "bao gom",
        "gồm",
        "gom",
        "như sau",
        "nhu sau",
        "cụ thể",
        "cu the",
        "ngoài ra",
        "ngoai ra",
        "sau đây",
        "sau day",
        "bên dưới",
        "ben duoi",
        "với",
        "voi",
        "qua",
        "tại",
        "tai",
        "và",
        "va",
        "hoặc",
        "hoac",
        "là",
        "la",
        "bất",
        "bat",
        "bất động",
        "bat dong",
    }
    return any(
        normalized_last_line.endswith(normalize_vietnamese_text(suffix))
        for suffix in dangling_suffixes
    )


def sanitize_answer(answer: str) -> str:
    """Dam bao answer la mot doan hoan chinh, khong tra ve cau dang do."""
    cleaned = _compact_answer_text(answer)
    if _looks_like_incomplete_answer(cleaned):
        logger.warning("Phat hien cau tra loi co ve bi cat ngang, dung fallback an toan")
        return INCOMPLETE_ANSWER_FALLBACK
    return cleaned


def _rerank_address_chunks(chunks: list[dict]) -> list[dict]:
    """
    Rerank các chunks dựa trên độ khớp từ khóa địa chỉ để đưa các chunk chứa địa chỉ cụ thể lên đầu.
    """
    address_keywords = ["địa chỉ", "tọa lạc", "nằm tại", "mai thị", "nha trang", "khánh hòa", "dia chi", "toa lac", "nam tai", "mai thi"]
    scored_chunks = []
    for chunk in chunks:
        content_lower = normalize_vietnamese_text(chunk.get("content", ""))
        score = sum(1 for kw in address_keywords if kw in content_lower)
        # Cộng thêm điểm ưu tiên lớn cho chunk có chứa tên đường "Mai Thị"
        if "mai thi" in content_lower:
            score += 5
        scored_chunks.append((score, chunk))
    
    scored_chunks.sort(key=lambda x: x[0], reverse=True)
    return [chunk for score, chunk in scored_chunks]


def _has_address_patterns(text: str) -> bool:
    """
    Kiểm tra xem văn bản có chứa các dấu hiệu địa chỉ hay không (số nhà, tên đường, phường, quận, thành phố, tỉnh...).
    """
    norm_text = normalize_vietnamese_text(text)
    address_indicators = [
        "mai thi", "so 79", "nha trang", "khanh hoa", 
        "duong ", "phuong ", "thanh pho ", "tinh ",
        "so nha", "quoc lo", "tinh lo", "vinh hai", "vinh hoa", "tay nha trang"
    ]
    return any(ind in norm_text for ind in address_indicators)


def _post_process_answer(answer: str, question: str, context_chunks: list[str]) -> str:
    """
    Hậu xử lý câu trả lời để tránh chatbot trả lời sai/chưa đầy đủ về địa chỉ.
    """
    q_norm = normalize_vietnamese_text(question)
    ans_norm = normalize_vietnamese_text(answer)
    
    is_address_query = _contains_any(q_norm, [
        "địa chỉ", "dia chi", "ở đâu", "o dau", "tọa lạc", "toa lac", 
        "nằm ở đâu", "nam o dau", "nằm tại", "nam tai", "vị trí", "vi tri"
    ])
    
    if is_address_query:
        has_address_in_context = any(_has_address_patterns(c) for c in context_chunks)
        if not has_address_in_context:
            logger.warning("Context không chứa địa chỉ hợp lệ cho câu hỏi địa chỉ. Dùng fallback.")
            return "Hiện tại dữ liệu mình có chưa đủ để xác định địa chỉ chính xác của trường."
        
        has_address_in_answer = _has_address_patterns(ans_norm)
        if not has_address_in_answer:
            logger.warning("Answer không chứa địa chỉ hợp lệ dù context có địa chỉ. Dùng fallback.")
            return "Hiện tại dữ liệu mình có chưa đủ để xác định địa chỉ chính xác của trường."
        
        has_misleading_list = _contains_any(ans_norm, [
            "cac dia chi sau day", "cac dia chi duoi day", "tai cac dia chi",
            "các địa chỉ sau đây", "các địa chỉ dưới đây", "tại các địa chỉ"
        ])
        if has_misleading_list and not _contains_any(ans_norm, ["mai thi", "so ", "phuong ", "duong "]):
            logger.warning("Answer chứa danh sách gây hiểu nhầm không có địa chỉ thực. Dùng fallback.")
            return "Hiện tại dữ liệu mình có chưa đủ để xác định địa chỉ chính xác của trường."
            
    return answer


def normalize_vietnamese_text(text: str) -> str:
    """Chuẩn hóa văn bản tiếng Việt để so khớp ổn định cả khi người dùng gõ không dấu."""
    import re
    t = text.replace("Đ", "D").replace("đ", "d")
    t = unicodedata.normalize("NFD", t)
    t = "".join(ch for ch in t if unicodedata.category(ch) != "Mn")
    t = t.lower().strip()
    t = re.sub(r"[^\w\s]", " ", t, flags=re.UNICODE)
    t = re.sub(r"\s+", " ", t).strip()
    return t

def _contains_any(normalized_text: str, keywords: list[str] | set[str]) -> bool:
    """Kiểm tra keyword sau khi chuẩn hóa để tránh lệch dấu tiếng Việt."""
    import re
    for kw in keywords:
        normalized_kw = normalize_vietnamese_text(kw)
        if not normalized_kw:
            continue
        if " " not in normalized_kw or len(normalized_kw) <= 2:
            pattern = rf"(?<!\w){re.escape(normalized_kw)}(?!\w)"
            if re.search(pattern, normalized_text):
                return True
        elif normalized_kw in normalized_text:
            return True
    return False

def get_jaccard_similarity(str1: str, str2: str) -> float:
    """Tính độ tương đồng Jaccard giữa hai chuỗi từ khóa."""
    words1 = set(str1.split())
    words2 = set(str2.split())
    if not words1 or not words2:
        return 0.0
    intersection = words1.intersection(words2)
    union = words1.union(words2)
    return len(intersection) / len(union)

def _history_fingerprint(history: list[dict]) -> str:
    """Tạo fingerprint ngắn cho cache để tránh dùng nhầm đáp án giữa các hội thoại."""
    if not history:
        return "no_history"
    payload = json.dumps(history[-settings.MAX_HISTORY_MESSAGES:], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]

def _find_faq_match(faq_data: list[dict], question: str) -> tuple[Optional[dict], Optional[dict]]:
    """
    Tìm FAQ phù hợp.
    - direct: khớp chính xác câu hỏi/từ khóa hoặc Jaccard rất cao.
    - medium: có từ khóa nằm trong câu hỏi, dùng làm ngữ cảnh ưu tiên.
    """
    norm_q = normalize_vietnamese_text(question)
    direct_faq = None
    medium_faq = None
    medium_score = 0

    personnel_direct = _build_personnel_direct_faq(faq_data, norm_q)
    if personnel_direct:
        return personnel_direct, None

    faculty_person_direct = _build_faculty_person_direct_faq(faq_data, norm_q)
    if faculty_person_direct:
        return faculty_person_direct, None

    faculty_roster_direct = _build_faculty_roster_direct_faq(faq_data, norm_q)
    if faculty_roster_direct:
        return faculty_roster_direct, None

    for entry in faq_data:
        answer = entry.get("answer", "")
        if not answer:
            continue

        norm_faq_q = normalize_vietnamese_text(entry.get("question", ""))
        normalized_keywords = [normalize_vietnamese_text(kw) for kw in entry.get("keywords", []) if kw]
        is_exact_q = norm_q == norm_faq_q
        is_exact_kw = any(norm_q == kw for kw in normalized_keywords)
        jaccard_score = get_jaccard_similarity(norm_q, norm_faq_q)

        if is_exact_q or is_exact_kw or jaccard_score >= 0.9:
            if entry.get("confidence") == "high":
                direct_faq = entry
                break

        overlap = sum(1 for kw in normalized_keywords if kw and kw in norm_q)
        if overlap > medium_score:
            medium_score = overlap
            medium_faq = entry

    return direct_faq, medium_faq

FACULTY_ROSTER_ALIASES = {
    "Khoa Công nghệ thông tin và Bán dẫn": {
        "cntt", "khoa cntt", "công nghệ thông tin", "cong nghe thong tin",
        "khoa công nghệ thông tin", "khoa cong nghe thong tin", "bán dẫn", "ban dan",
        "khoa bán dẫn", "khoa ban dan", "it"
    },
    "Khoa Kinh tế và Quản trị": {
        "ktqt", "khoa ktqt", "kinh tế", "kinh te", "khoa kinh tế", "khoa kinh te",
        "quản trị", "quan tri", "khoa quản trị", "khoa quan tri",
        "kinh tế và quản trị", "kinh te va quan tri"
    },
    "Khoa Du lịch": {
        "du lịch", "du lich", "khoa du lịch", "khoa du lich"
    },
    "Khoa Luật và Quản lý Nhà nước": {
        "luật", "luat", "khoa luật", "khoa luat", "quản lý nhà nước", "quan ly nha nuoc",
        "khoa quản lý nhà nước", "khoa quan ly nha nuoc", "luật và quản lý", "luat va quan ly"
    },
    "Khoa Ngôn ngữ và Văn hóa": {
        "nnvh", "khoa nnvh", "ngôn ngữ", "ngon ngu", "khoa ngôn ngữ", "khoa ngon ngu",
        "văn hóa", "van hoa", "khoa văn hóa", "khoa van hoa", "tiếng anh", "tieng anh",
        "tiếng trung", "tieng trung", "tiếng hàn", "tieng han"
    },
    "Khoa Thiết kế và Truyền thông": {
        "tktt", "khoa tktt", "thiết kế", "thiet ke", "khoa thiết kế", "khoa thiet ke",
        "truyền thông", "truyen thong", "khoa truyền thông", "khoa truyen thong",
        "thiết kế đồ họa", "thiet ke do hoa"
    },
    "Khoa Khoa học cơ bản": {
        "khcb", "khoa khcb", "khoa học cơ bản", "khoa hoc co ban",
        "khoa khoa học cơ bản", "khoa khoa hoc co ban"
    },
    "Khoa Y Dược": {
        "y dược", "y duoc", "khoa y dược", "khoa y duoc", "điều dưỡng", "dieu duong",
        "khoa học y sinh", "khoa hoc y sinh", "y sinh"
    },
}

ACADEMIC_TITLE_PREFIXES = (
    "GS.TS.BS.",
    "PGS.TS.BS.",
    "PGS.TS.",
    "GS.TS.",
    "TS.BS.",
    "ThS.",
    "TS.",
    "GS.",
    "PGS.",
    "BS.",
)


PERSONNEL_LOOKUP_TERMS = {
    "ai", "là ai", "la ai", "chức vụ", "chuc vu", "giữ chức", "giu chuc",
    "vai trò", "vai tro", "phụ trách", "phu trach", "đảm nhiệm", "dam nhiem",
    "hiệu trưởng", "hieu truong", "ban giám hiệu", "ban giam hieu",
    "trưởng khoa", "truong khoa", "phó trưởng khoa", "pho truong khoa",
    "phó trưởng bộ môn", "pho truong bo mon", "chủ tịch", "chu tich",
    "thư ký khoa", "thu ky khoa", "email", "số điện thoại", "so dien thoai",
}

ROLE_TARGETS = {
    "phó trưởng bộ môn": {"pho truong bo mon", "pho bo mon"},
    "chủ tịch sáng lập": {"chu tich sang lap", "chu tich", "sang lap trung tam"},
    "hiệu trưởng": {"hieu truong", "hieu truong truong", "thay hieu truong", "co hieu truong"},
    "phó trưởng khoa": {"pho truong khoa", "pho khoa", "pho phu trach"},
    "trưởng khoa": {"truong khoa", "truong khoa nao", "truong khoa la ai"},
    "thư ký khoa": {"thu ky khoa", "thu ky"},
    "phụ trách": {"phu trach", "ai phu trach"},
}


def _build_personnel_direct_faq(faq_data: list[dict], normalized_question: str) -> Optional[dict]:
    """Tra loi truc tiep cac cau hoi suy luan ve nhan su, chuc vu va don vi."""
    records = _collect_personnel_records(faq_data)
    if not records or not _is_personnel_lookup_question(normalized_question):
        return None

    unit_filter = _detect_personnel_unit(normalized_question)
    role_filter = _detect_role_target(normalized_question)

    if _contains_any(normalized_question, {"ban giám hiệu", "ban giam hieu"}):
        leadership_records = [
            r for r in records
            if _is_leadership_record(r)
            and (not role_filter or role_filter in r["role_norm"])
        ]
        if leadership_records:
            return _build_personnel_list_faq(
                leadership_records,
                "Ban giám hiệu Trường Đại học Thái Bình Dương",
                "Theo dữ liệu nhân sự cục bộ, Ban giám hiệu hiện có thông tin công bố như sau:"
            )

    if role_filter and not _question_has_person_name(normalized_question, records):
        role_records = [
            r for r in records
            if _record_matches_role_filter(r, role_filter)
            and (not unit_filter or unit_filter in r["unit_norm"])
        ]
        structured_role_records = [r for r in role_records if r.get("source_rank") == 0]
        if structured_role_records:
            role_records = structured_role_records
        if role_records:
            title = f"Nhân sự giữ chức vụ {role_filter}"
            intro = f"Theo dữ liệu nhân sự cục bộ, thông tin về chức vụ {role_filter} là:"
            return _build_personnel_list_faq(role_records, title, intro)

    matched_records = _match_personnel_records(records, normalized_question)
    if unit_filter:
        matched_records = [r for r in matched_records if unit_filter in r["unit_norm"]]

    if not matched_records:
        return None

    # Khi hỏi chức vụ, ưu tiên dữ liệu nhân sự có role rõ ràng hơn dòng roster chỉ có học vị/tên.
    role_records = [r for r in matched_records if r.get("role")]
    if _contains_any(normalized_question, PERSONNEL_LOOKUP_TERMS) and role_records:
        structured_role_records = [r for r in role_records if r.get("source_rank") == 0]
        if structured_role_records:
            role_records = structured_role_records
        matched_records = role_records

    matched_records = _dedupe_personnel_records(matched_records)

    if len(matched_records) == 1:
        record = matched_records[0]
        answer = _format_single_personnel_answer(record)
        return _personnel_faq_payload(
            question="Tra cứu thông tin nhân sự theo câu hỏi suy luận",
            answer=answer,
            title=record["source_title"],
            source_url=record["source_url"],
            local_path=record["local_path"],
            last_verified=record["last_verified"],
        )

    intro = "Tìm thấy nhiều nhân sự có thể khớp với cách hỏi này. Bạn có thể xem các thông tin sau:"
    return _build_personnel_list_faq(matched_records, "Tra cứu nhân sự theo tên", intro)


def _is_personnel_lookup_question(normalized_question: str) -> bool:
    """Nhan dien cau hoi ve nhan su/chuc vu, ke ca cach hoi ngan nhu 'thay Lap'."""
    if _contains_any(normalized_question, PERSONNEL_LOOKUP_TERMS):
        return True
    if _contains_any(normalized_question, {"thầy", "thay", "cô", "co", "gs", "pgs", "ts", "ths"}):
        return True
    return False


def _collect_personnel_records(faq_data: list[dict]) -> list[dict]:
    """Gom nhan su co cau truc tu FAQ people va cac dong roster giang vien."""
    records = []
    for entry in faq_data:
        for person in entry.get("people", []) or []:
            record = _person_record_from_structured_entry(person, entry)
            if record:
                records.append(record)

    # Roster vẫn là nguồn bổ sung để hỏi "thầy/cô X là ai" nếu chưa có role trong people.
    for entry in faq_data:
        if _is_faculty_roster_entry(entry):
            for person in _extract_people_from_roster_entry(entry):
                records.append(_person_record_from_roster_person(person))

    return records


def _person_record_from_structured_entry(person: dict, entry: dict) -> Optional[dict]:
    name = (person.get("name") or "").strip()
    if not name:
        return None
    display_name = (person.get("display_name") or name).strip()
    role = (person.get("role") or "").strip()
    unit = (person.get("unit") or "").strip()
    record = {
        "name": name,
        "display_name": display_name,
        "normalized_name": normalize_vietnamese_text(name),
        "role": role,
        "role_norm": normalize_vietnamese_text(role),
        "unit": unit,
        "unit_norm": normalize_vietnamese_text(unit),
        "section": (person.get("section") or unit or "Nhân sự").strip(),
        "email": (person.get("email") or "").strip(),
        "phone": (person.get("phone") or "").strip(),
        "term": (person.get("term") or "").strip(),
        "source_title": entry.get("source_title", "Thông tin nhân sự"),
        "source_url": entry.get("source_url") or entry.get("local_path") or "data/raw/faq",
        "local_path": entry.get("local_path") or "data/raw/faq/personnel_roles_faq.json",
        "last_verified": entry.get("last_verified", ""),
        "source_rank": 0,
    }
    record["aliases"] = _person_aliases(record["normalized_name"])
    return record


def _person_record_from_roster_person(person: dict) -> dict:
    role = ""
    if " - " in person["display_line"]:
        role = person["display_line"].split(" - ", 1)[1].strip()
    record = {
        "name": person["name"],
        "display_name": person["display_line"].split(" - ", 1)[0].strip(),
        "normalized_name": person["normalized_name"],
        "role": role,
        "role_norm": normalize_vietnamese_text(role),
        "unit": person["faculty"],
        "unit_norm": normalize_vietnamese_text(person["faculty"]),
        "section": person["section"],
        "email": "",
        "phone": "",
        "term": "",
        "source_title": person["source_title"],
        "source_url": person["source_url"],
        "local_path": person["local_path"],
        "last_verified": person["last_verified"],
        "source_rank": 2,
    }
    record["aliases"] = _person_aliases(record["normalized_name"])
    return record


def _person_aliases(normalized_name: str) -> set[str]:
    parts = normalized_name.split()
    aliases = {normalized_name}
    if len(parts) >= 2:
        aliases.add(" ".join(parts[-2:]))
    if parts and len(parts[-1]) >= 3:
        aliases.add(parts[-1])
    return aliases


def _match_personnel_records(records: list[dict], normalized_question: str) -> list[dict]:
    """So khop theo ten day du, hai tu cuoi hoac ten goi ngan neu khong mo ho."""
    direct_matches = []
    alias_matches = []
    alias_to_records: dict[str, list[dict]] = {}

    for record in records:
        if _contains_person_name(normalized_question, record["normalized_name"]):
            direct_matches.append(record)
        for alias in record["aliases"]:
            alias_to_records.setdefault(alias, []).append(record)

    if direct_matches:
        return direct_matches

    for alias, alias_records in alias_to_records.items():
        if len(alias.split()) >= 2 and any(alias == r["normalized_name"] for r in alias_records) and _contains_person_name(normalized_question, alias):
            alias_matches.extend(alias_records)
        elif len(alias.split()) >= 2 and _contains_cued_name_alias(normalized_question, alias):
            alias_matches.extend(alias_records)
        elif len(alias.split()) == 1 and _contains_short_name_alias(normalized_question, alias):
            alias_matches.extend(alias_records)

    return alias_matches


def _contains_short_name_alias(normalized_question: str, alias: str) -> bool:
    if not alias or len(alias) < 3:
        return False
    return _contains_cued_name_alias(normalized_question, alias)


def _contains_cued_name_alias(normalized_question: str, alias: str) -> bool:
    cue = r"(thay|co|ten|ong|ba|gs|pgs|ts|ths|ngnd)"
    pattern = rf"(?<!\w){cue}\s+{re.escape(alias)}(?!\w)"
    return re.search(pattern, normalized_question) is not None


def _question_has_person_name(normalized_question: str, records: list[dict]) -> bool:
    return bool(_match_personnel_records(records, normalized_question))


def _detect_role_target(normalized_question: str) -> Optional[str]:
    for role_name, aliases in ROLE_TARGETS.items():
        if _contains_any(normalized_question, aliases):
            return normalize_vietnamese_text(role_name)
    return None


def _record_matches_role_filter(record: dict, role_filter: str) -> bool:
    role_norm = record.get("role_norm", "")
    if role_filter == "phu trach":
        return "phu trach" in role_norm or role_norm == "truong khoa"
    return role_filter in role_norm


def _detect_personnel_unit(normalized_question: str) -> Optional[str]:
    requested_faculty = _detect_requested_faculty(normalized_question)
    if requested_faculty:
        return normalize_vietnamese_text(requested_faculty)
    if _contains_any(normalized_question, {"ban giám hiệu", "ban giam hieu"}):
        return "ban giam hieu"
    return None


def _is_leadership_record(record: dict) -> bool:
    return "ban giam hieu" in record["unit_norm"] or "hieu truong" in record["role_norm"]


def _dedupe_personnel_records(records: list[dict]) -> list[dict]:
    deduped = []
    seen = set()
    for record in sorted(records, key=lambda item: item.get("source_rank", 9)):
        key = (
            record["normalized_name"],
            record["role_norm"],
            record["unit_norm"],
            record.get("email", ""),
            record.get("phone", ""),
        )
        if key in seen:
            continue
        seen.add(key)
        deduped.append(record)
    return deduped


def _format_single_personnel_answer(record: dict) -> str:
    name = record["display_name"]
    if record.get("role"):
        answer = f"Theo dữ liệu nhân sự cục bộ, {name} giữ chức vụ {record['role']} tại {record['unit']}."
    else:
        answer = (
            f"Theo dữ liệu đội ngũ giảng viên/chuyên gia, {name} được liệt kê trong {record['unit']} "
            f"ở nhóm {record['section']}. Dữ liệu hiện tại chưa công bố chức vụ quản lý riêng cho nhân sự này."
        )

    details = []
    if record.get("term"):
        details.append(f"Nhiệm kỳ/thời gian: {record['term']}")
    if record.get("email"):
        details.append(f"Email: {record['email']}")
    if record.get("phone"):
        details.append(f"Điện thoại: {record['phone']}")
    if details:
        answer += "\n\n" + "\n".join(f"- {item}" for item in details)
    return answer


def _build_personnel_list_faq(records: list[dict], title: str, intro: str) -> dict:
    records = _dedupe_personnel_records(records)
    lines = [intro]
    for record in records:
        role_part = f" - {record['role']}" if record.get("role") else ""
        unit_part = f" ({record['unit']})" if record.get("unit") else ""
        extra = []
        if record.get("term"):
            extra.append(record["term"])
        if record.get("email"):
            extra.append(record["email"])
        if record.get("phone"):
            extra.append(record["phone"])
        extra_part = f" | {', '.join(extra)}" if extra else ""
        lines.append(f"- {record['display_name']}{role_part}{unit_part}{extra_part}")

    first = records[0]
    return _personnel_faq_payload(
        question=title,
        answer="\n".join(lines),
        title=title,
        source_url=first["source_url"],
        local_path=first["local_path"],
        last_verified=first["last_verified"],
    )


def _personnel_faq_payload(
    question: str,
    answer: str,
    title: str,
    source_url: str,
    local_path: str,
    last_verified: str,
) -> dict:
    return {
        "question": question,
        "answer": answer,
        "source_url": source_url,
        "source_title": title,
        "last_verified": last_verified,
        "confidence": "high",
        "keywords": ["nhân sự", "chức vụ", "ban giám hiệu", "hiệu trưởng", "trưởng khoa"],
        "local_path": local_path,
    }


def _build_faculty_person_direct_faq(faq_data: list[dict], normalized_question: str) -> Optional[dict]:
    """Tra loi truc tiep khi nguoi dung hoi ve mot ten co trong roster giang vien."""
    if not normalized_question:
        return None

    roster_entries = [entry for entry in faq_data if _is_faculty_roster_entry(entry)]
    if not roster_entries:
        return None

    matches = []
    for entry in roster_entries:
        for person in _extract_people_from_roster_entry(entry):
            if person["normalized_name"] and _contains_person_name(normalized_question, person["normalized_name"]):
                matches.append(person)

    if not matches:
        return None

    # Cung mot nguoi co the nam trong nhieu muc; loai trung theo ten + khoa + dong goc.
    deduped_matches = []
    seen = set()
    for person in matches:
        key = (person["normalized_name"], person["faculty"], person["display_line"])
        if key in seen:
            continue
        seen.add(key)
        deduped_matches.append(person)

    if len(deduped_matches) == 1:
        person = deduped_matches[0]
        answer = (
            f"{person['name']} có trong danh sách đội ngũ giảng viên/chuyên gia của Trường Đại học Thái Bình Dương.\n\n"
            f"- Thông tin công bố: {person['display_line']}\n"
            f"- Khoa/đơn vị: {person['faculty']}\n"
            f"- Nhóm thông tin: {person['section']}\n\n"
            "Hiện dữ liệu cục bộ chỉ công bố người này trong danh sách đội ngũ; chưa có tiểu sử hoặc mô tả chi tiết hơn."
        )
        source_title = person["source_title"]
        source_url = person["source_url"]
        local_path = person["local_path"]
    else:
        lines = [
            "Tìm thấy các thông tin sau trong danh sách đội ngũ giảng viên/chuyên gia của Trường Đại học Thái Bình Dương:"
        ]
        for person in deduped_matches:
            lines.append(
                f"- {person['display_line']} | {person['faculty']} | {person['section']}"
            )
        lines.append("\nHiện dữ liệu cục bộ chưa có tiểu sử hoặc mô tả chi tiết hơn cho các nhân sự này.")
        answer = "\n".join(lines)
        source_title = "Đội ngũ Giảng viên - tra cứu theo tên"
        source_url = deduped_matches[0]["source_url"]
        local_path = deduped_matches[0]["local_path"]

    return {
        "question": "Tra cuu thong tin giang vien theo ten",
        "answer": answer,
        "source_url": source_url,
        "source_title": source_title,
        "last_verified": deduped_matches[0]["last_verified"],
        "confidence": "high",
        "keywords": ["giảng viên", "thầy", "cô", "là ai", "thông tin giảng viên"],
        "local_path": local_path,
    }


def _contains_person_name(normalized_question: str, normalized_name: str) -> bool:
    """So khop ten nguoi theo bien tu, tranh khop mot phan qua ngan."""
    if not normalized_name or len(normalized_name.split()) < 2:
        return False
    pattern = rf"(?<!\w){re.escape(normalized_name)}(?!\w)"
    return re.search(pattern, normalized_question) is not None


def _extract_people_from_roster_entry(entry: dict) -> list[dict]:
    """Trich tung nhan su tu answer cua FAQ roster theo cac dong bullet."""
    people = []
    faculty = _faculty_label_from_entry(entry)
    section = "Đội ngũ giảng viên/chuyên gia"

    for raw_line in entry.get("answer", "").splitlines():
        line = raw_line.strip()
        normalized_line = normalize_vietnamese_text(line)
        if not line:
            continue
        if "ban nhan su phu trach" in normalized_line:
            section = "Ban/nhân sự phụ trách"
            continue
        if "giang vien chuyen gia" in normalized_line:
            section = "Giảng viên/chuyên gia"
            continue
        if not line.startswith("-"):
            continue

        display_line = line.lstrip("-").strip()
        if not display_line:
            continue

        name_part = display_line.split(" - ", 1)[0].strip()
        name = _strip_academic_title(name_part)
        normalized_name = normalize_vietnamese_text(name)
        if len(normalized_name.split()) < 2:
            continue

        people.append({
            "name": name,
            "normalized_name": normalized_name,
            "display_line": display_line,
            "faculty": faculty,
            "section": section,
            "source_title": entry.get("source_title", "Đội ngũ Giảng viên"),
            "source_url": entry.get("source_url") or "https://tbd.edu.vn/doi-ngu-giang-vien/",
            "local_path": entry.get("local_path") or "data/raw/faq/faculty_lecturers_faq.json",
            "last_verified": entry.get("last_verified", ""),
        })

    return people


def _strip_academic_title(text: str) -> str:
    """Bo hoc ham/hoc vi o dau chuoi de lay ten dung cho so khop."""
    cleaned = text.strip()
    changed = True
    while changed:
        changed = False
        for prefix in ACADEMIC_TITLE_PREFIXES:
            if cleaned.lower().startswith(prefix.lower()):
                cleaned = cleaned[len(prefix):].strip()
                changed = True
                break
    return cleaned


def _faculty_label_from_entry(entry: dict) -> str:
    """Lay ten khoa ngan gon tu source_title/question cua FAQ roster."""
    source_title = entry.get("source_title", "").strip()
    if " - " in source_title:
        return source_title.split(" - ", 1)[1].strip()

    question = entry.get("question", "").strip()
    match = re.search(r"Giảng viên\s+(.+?)\s+gồm", question, flags=re.IGNORECASE)
    if match:
        return match.group(1).strip()

    return "Đội ngũ Giảng viên"


def _build_faculty_roster_direct_faq(faq_data: list[dict], normalized_question: str) -> Optional[dict]:
    """
    Trả về FAQ direct cho câu hỏi danh sách giảng viên.
    Nếu hỏi một khoa cụ thể, trả khoa đó. Nếu hỏi "các khoa/toàn bộ", gom toàn bộ khoa.
    """
    if not _is_faculty_roster_request(normalized_question):
        return None

    roster_entries = [entry for entry in faq_data if _is_faculty_roster_entry(entry)]
    if not roster_entries:
        return None

    requested_faculty = _detect_requested_faculty(normalized_question)
    if requested_faculty:
        for entry in roster_entries:
            if _entry_matches_faculty(entry, requested_faculty):
                return entry
        return None

    ordered_entries = sorted(roster_entries, key=lambda item: item.get("source_title", ""))
    answer_parts = ["Danh sách giảng viên/chuyên gia theo từng khoa được công bố trên trang Đội ngũ Giảng viên của Trường Đại học Thái Bình Dương:"]
    for entry in ordered_entries:
        title = entry.get("source_title", "").replace("Đội ngũ Giảng viên - ", "").strip()
        answer_parts.append(f"\n**{title}**\n{entry.get('answer', '').strip()}")

    return {
        "question": "Danh sách giảng viên các khoa gồm những ai?",
        "answer": "\n".join(answer_parts),
        "source_url": "https://tbd.edu.vn/doi-ngu-giang-vien/",
        "source_title": "Đội ngũ Giảng viên - tất cả khoa",
        "last_verified": "2026-06-14T00:00:00Z",
        "confidence": "high",
        "keywords": ["giảng viên các khoa", "danh sách giảng viên", "toàn bộ giảng viên"],
        "local_path": "data/raw/faq/faculty_lecturers_faq.json",
    }

def _detect_requested_faculty(normalized_question: str) -> Optional[str]:
    """Tìm khoa cụ thể được hỏi trong câu hỏi giảng viên."""
    for faculty_name, aliases in FACULTY_ROSTER_ALIASES.items():
        if _contains_any(normalized_question, aliases):
            return faculty_name
    return None

def _entry_matches_faculty(entry: dict, faculty_name: str) -> bool:
    """So khớp một FAQ roster với tên khoa chuẩn."""
    source_title = normalize_vietnamese_text(entry.get("source_title", ""))
    question = normalize_vietnamese_text(entry.get("question", ""))
    faculty_norm = normalize_vietnamese_text(faculty_name)
    return faculty_norm in source_title or faculty_norm in question

def _is_all_faculties_request(normalized_question: str) -> bool:
    """Nhận diện câu hỏi muốn lấy roster tất cả khoa."""
    all_terms = {
        "các khoa", "cac khoa", "toàn bộ khoa", "toan bo khoa", "tất cả khoa", "tat ca khoa",
        "mọi khoa", "moi khoa", "toàn trường", "toan truong", "tất cả giảng viên", "tat ca giang vien"
    }
    return _contains_any(normalized_question, all_terms)

def _is_faculty_roster_request(normalized_question: str) -> bool:
    """Nhận diện câu hỏi muốn lấy danh sách giảng viên/cán bộ theo khoa."""
    lecturer_terms = {
        "giảng viên", "giang vien", "giáo viên", "giao vien", "thầy cô", "thay co",
        "cán bộ", "can bo", "nhân sự", "nhan su", "đội ngũ", "doi ngu",
        "trưởng khoa", "truong khoa", "phó trưởng khoa", "pho truong khoa",
        "thư ký khoa", "thu ky khoa"
    }
    roster_terms = {
        "danh sách", "danh sach", "toàn bộ", "toan bo", "gồm những ai", "gom nhung ai",
        "những ai", "nhung ai", "liệt kê", "liet ke", "tất cả", "tat ca", "list"
    }
    faculty_terms = {
        "khoa", "cntt", "ktqt", "khcb", "du lịch", "du lich", "luật", "luat",
        "ngôn ngữ", "ngon ngu", "thiết kế", "thiet ke", "truyền thông", "truyen thong",
        "y dược", "y duoc", "bán dẫn", "ban dan", "công nghệ thông tin", "cong nghe thong tin",
        "kinh tế", "kinh te", "quản trị", "quan tri", "khoa học cơ bản", "khoa hoc co ban"
    }
    has_lecturer_term = _contains_any(normalized_question, lecturer_terms)
    has_roster_term = _contains_any(normalized_question, roster_terms)
    has_faculty_term = _contains_any(normalized_question, faculty_terms)
    return has_lecturer_term and (has_roster_term or has_faculty_term)

def _is_faculty_roster_entry(entry: dict) -> bool:
    """Xác định FAQ chứa danh sách giảng viên của một khoa cụ thể."""
    source_title = normalize_vietnamese_text(entry.get("source_title", ""))
    local_path = normalize_vietnamese_text(entry.get("local_path", ""))
    question = normalize_vietnamese_text(entry.get("question", ""))
    is_faculty_file = "faculty_lecturers_faq" in local_path
    is_faculty_title = source_title.startswith("doi ngu giang vien khoa")
    is_faculty_question = question.startswith("giang vien khoa")
    return is_faculty_file or is_faculty_title or is_faculty_question

def _build_faq_source(entry: dict) -> dict:
    """Tạo source chuẩn cho FAQ direct hoặc FAQ fallback."""
    source_url = entry.get("source_url") or entry.get("local_path") or "data/raw/faq"
    return {
        "title": entry.get("source_title", "Câu hỏi thường gặp đã biên soạn"),
        "source": source_url,
        "source_type": "curated_faq",
        "snippet": entry.get("answer", "")[:200],
        "distance": 0.0,
        "original_url": entry.get("source_url") or None,
        "local_path": entry.get("local_path") or None
    }

def needs_query_rewrite(question: str, conversation_history: list[dict]) -> bool:
    """
    Chỉ viết lại câu hỏi khi:
    1. Có lịch sử hội thoại trước đó.
    2. Câu hỏi phụ thuộc rõ ràng vào ngữ cảnh cũ (chứa từ khóa chỉ định/đại từ chỉ định).
    """
    if not conversation_history:
        return False

    q_lower = normalize_vietnamese_text(question)
    indicators = [
        "ngành đó", "ngành này", "học phí đó", "chương trình này", "cái đó", "cái này",
        "nó", "vậy còn", "thế còn", "còn cái này", "ở đó", "ở đây"
    ]
    return _contains_any(q_lower, indicators)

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
    is_out_of_scope = _contains_any(q_norm, out_of_scope_keywords)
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
    is_follow_up_phrase = _contains_any(q_norm, follow_up_indicators)
    
    # 4. Kiểm tra sự cần thiết phải làm rõ thông tin (Clarification)
    tuition_keywords = ["học phí", "tiền học", "kinh phí", "chi phí học", "nộp học", "nộp tiền", "hoc phi", "tien hoc"]
    has_tuition_kw = _contains_any(q_norm, tuition_keywords)
    
    majors_keywords = [
        "cntt", "công nghệ thông tin", "quản trị", "kinh doanh", "ngôn ngữ", "luật", 
        "đông phương", "tài chính", "ngân hàng", "kế toán", "du lịch", "nhà hàng", 
        "khách sạn", "thiết kế", "đồ họa", "truyền thông", "marketing", "truyền thông đa phương tiện",
        "công nghệ thông tin", "quan tri", "kinh doanh", "ngon ngu", "luat", "dong phuong",
        "tai chinh", "ngan hang", "ke toan", "du lich", "nha hang", "khach san", "thiet ke",
        "do hoa", "truyen thong", "marketing"
    ]
    has_major_kw = _contains_any(q_norm, majors_keywords)
    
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
    if _contains_any(q_norm, ["học bổng", "hoc bong", "miễn giảm", "mien giam", "ưu đãi", "uu dai"]):
        intent = "scholarship"
    elif has_tuition_kw:
        intent = "tuition"
    elif _contains_any(q_norm, [
        "ban giám hiệu", "ban giam hieu", "hiệu trưởng", "hieu truong",
        "chức vụ", "chuc vu", "giữ chức", "giu chuc", "vai trò", "vai tro",
        "phụ trách", "phu trach", "trưởng khoa", "truong khoa",
        "phó trưởng khoa", "pho truong khoa", "phó trưởng bộ môn", "pho truong bo mon",
        "chủ tịch", "chu tich", "thư ký khoa", "thu ky khoa"
    ]):
        intent = "personnel"
    elif _contains_any(q_norm, [
        "giảng viên", "giang vien", "giáo viên", "giao vien", "thầy", "thay",
        "đội ngũ", "doi ngu", "trưởng khoa", "truong khoa", "phó trưởng khoa", "pho truong khoa",
        "ts", "ths", "pgs", "gs"
    ]):
        intent = "faculty"
    elif _contains_any(q_norm, ["ngành", "chuyên ngành", "đào tạo", "học ngành gì", "nganh", "chuyen nganh", "dao tao"]):
        intent = "program"
    elif _contains_any(q_norm, ["xét tuyển", "tuyển sinh", "nộp hồ sơ", "đăng ký", "điểm chuẩn", "xet tuyen", "tuyen sinh", "nop ho so", "dang ky", "diem chuan", "phương thức xét", "phuong thuc xet"]):
        intent = "admission"
    elif _contains_any(q_norm, ["địa chỉ", "dia chi", "ở đâu", "o dau", "tọa lạc", "toa lac", "nằm ở đâu", "nam o dau", "nằm tại", "nam tai", "vị trí", "vi tri"]):
        intent = "address"
    elif _contains_any(q_norm, ["liên hệ", "sđt", "số điện thoại", "hotline", "email", "phòng tuyển sinh", "lien he", "so dien thoai", "phong tuyen sinh"]):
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
        "search_strategy": "hybrid",
        "rewritten_query": None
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

    # Tải dữ liệu FAQ và kiểm tra database trước các nhánh cần dùng nguồn dữ liệu
    faq_data, faq_hash = load_faq_data()
    try:
        db_count = get_collection().count()
    except Exception as e:
        logger.error("Lỗi khi kết nối/đếm ChromaDB collection: %s", str(e))
        db_count = -1

    # Step 3: FAQ direct answer (Fast Path)
    direct_faq, medium_faq = _find_faq_match(faq_data, question)

    if direct_faq:
        answer = sanitize_answer(direct_faq["answer"])
        sources = [_build_faq_source(direct_faq)]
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

    # Step 3.5: Clarification check. Chỉ hỏi lại sau khi đã thử FAQ direct.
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

    # Step 4: Conditional query rewrite
    rewrite_start = time.perf_counter()
    if needs_rewrite:
        standalone_query = await asyncio.to_thread(rewrite_query_with_history, question, history)
        perf["rewrite_called"] = True
        perf["rewritten_query"] = standalone_query
    else:
        standalone_query = question
    _ = (time.perf_counter() - rewrite_start) * 1000

    # Step 4.5: Check cache
    history_fingerprint = _history_fingerprint(history)
    cached_val = response_cache.get(
        query=standalone_query,
        db_count=db_count,
        faq_hash=faq_hash,
        model_id=settings.GEMINI_MODEL_ID,
        prompt_version=PROMPT_VERSION,
        history_fingerprint=history_fingerprint
    )
    if cached_val:
        perf["cache_hit"] = True
        cached_answer = sanitize_answer(cached_val["answer"])
        conversation_store.add_message(conversation_id, "user", question)
        conversation_store.add_message(conversation_id, "assistant", cached_answer)
        
        perf["total_ms"] = int((time.perf_counter() - start_time) * 1000)
        logger.info("Cache hit | total_ms: %d", perf["total_ms"])
        
        return {
            "answer": cached_answer,
            "sources": cached_val["sources"],
            "has_context": cached_val["has_context"],
            "retrieved_count": cached_val["retrieved_count"],
            "conversation_id": conversation_id,
            "answer_type": cached_val["answer_type"],
            "performance": perf
        }

    # Step 5: Hybrid retrieval
    n_results = settings.TOP_K_RESULTS
    if intent == "address":
        n_results = 12
        
    retrieved_chunks, retrieval_metrics = query_similar_with_metrics(
        question_text=standalone_query,
        n_results=n_results
    )
    perf["embedding_ms"] = int(retrieval_metrics.get("embedding_ms", 0))
    perf["vector_search_ms"] = int(retrieval_metrics.get("vector_search_ms", 0))

    relevant_chunks = _filter_relevant_chunks(retrieved_chunks)
    
    # Rerank vector chunks if address intent
    if intent == "address":
        relevant_chunks = _rerank_address_chunks(relevant_chunks)
        
    # Prioritize FAQs containing address information if address intent
    if intent == "address" and faq_data:
        address_faq_chunks = []
        for entry in faq_data:
            q_lower = normalize_vietnamese_text(entry.get("question", ""))
            ans_lower = normalize_vietnamese_text(entry.get("answer", ""))
            if "dia chi" in q_lower or "toa lac" in q_lower or "79 mai thi" in ans_lower:
                faq_chunk = {
                    "content": f"Câu hỏi thường gặp: {entry['question']}\nTrả lời: {entry['answer']}",
                    "metadata": {
                        "source": entry.get("source_url") or entry.get("local_path", ""),
                        "source_type": "curated_faq",
                        "title": entry.get("source_title", "Câu hỏi thường gặp đã biên soạn"),
                        "section": "Curated FAQ",
                        "ingested_at": entry.get("last_verified", ""),
                        "source_priority": 1,
                        "content_hash": hashlib.sha256(entry["answer"].encode("utf-8")).hexdigest(),
                        "local_path": entry.get("local_path", ""),
                        "original_url": entry.get("source_url", "")
                    },
                    "distance": 0.0,
                    "chunk_id": f"faq_addr_{hashlib.sha256(entry['question'].encode('utf-8')).hexdigest()[:10]}"
                }
                address_faq_chunks.append(faq_chunk)
        # Chèn các FAQ địa chỉ lên đầu relevant_chunks (giữ thứ tự ban đầu bằng reversed)
        for faq_c in reversed(address_faq_chunks):
            if not any(c.get("metadata", {}).get("content_hash") == faq_c["metadata"]["content_hash"] for c in relevant_chunks):
                relevant_chunks.insert(0, faq_c)
                perf["faq_matched"] = True
    
    if medium_faq:
        faq_chunk = {
            "content": f"Câu hỏi thường gặp: {medium_faq['question']}\nTrả lời: {medium_faq['answer']}",
            "metadata": {
                "source": medium_faq.get("source_url") or medium_faq.get("local_path", ""),
                "source_type": "curated_faq",
                "title": medium_faq.get("source_title", "Câu hỏi thường gặp đã biên soạn"),
                "section": "Curated FAQ",
                "ingested_at": medium_faq.get("last_verified", ""),
                "source_priority": 1 if medium_faq.get("source_url") else 3,
                "content_hash": hashlib.sha256(medium_faq["answer"].encode("utf-8")).hexdigest(),
                "local_path": medium_faq.get("local_path", ""),
                "original_url": medium_faq.get("source_url", "")
            },
            "distance": 0.0,
            "chunk_id": f"faq_{hashlib.sha256(medium_faq['question'].encode('utf-8')).hexdigest()[:10]}"
        }
        if not any(c.get("metadata", {}).get("content_hash") == faq_chunk["metadata"]["content_hash"] for c in relevant_chunks):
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
        meta = c.get("metadata", {})
        title = meta.get("title", "Không rõ tiêu đề")
        source_type = meta.get("source_type", "Không rõ loại nguồn")
        source_url = meta.get("source", "Không rõ URL")
        
        formatted_chunk = (
            f"Nguồn tài liệu: {title}\n"
            f"Loại nguồn: {source_type}\n"
            f"URL: {source_url}\n"
            f"Nội dung:\n{c['content']}"
        )
        
        if current_length + len(formatted_chunk) > 4000:
            if not context_texts:
                context_texts.append(formatted_chunk)
                final_chunks.append(c)
            break
        context_texts.append(formatted_chunk)
        final_chunks.append(c)
        current_length += len(formatted_chunk)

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
            timeout=settings.GEMINI_GENERATION_TIMEOUT_SECONDS
        )
    except Exception as e:
        is_timeout = isinstance(e, asyncio.TimeoutError)
        error_type_str = "timeout" if is_timeout else "lỗi kết nối/quota"
        logger.error("Lỗi khi gọi Gemini (%s): %s", error_type_str, str(e))
        perf["gemini_called"] = False
        
        # Chiến lược Fallback cục bộ thông minh (Resilient Intelligence)
        if medium_faq:
            logger.info("Fallback thành công: Sử dụng câu trả lời từ Curated FAQ")
            answer = sanitize_answer(medium_faq["answer"])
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
    sanitized_answer = sanitize_answer(answer)
    processed_answer = _post_process_answer(sanitized_answer, question, context_texts)
    if processed_answer != sanitized_answer:
        answer = processed_answer
        answer_type = "fallback"
    else:
        if sanitized_answer == INCOMPLETE_ANSWER_FALLBACK and answer != INCOMPLETE_ANSWER_FALLBACK:
            answer_type = "fallback"
        answer = sanitized_answer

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
            history_fingerprint=history_fingerprint,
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
