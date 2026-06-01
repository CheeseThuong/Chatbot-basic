# -*- coding: utf-8 -*-
"""
Client tuong tac voi Google Gemini API.
Cung cap 4 chuc nang chinh:
  - embed_document: nhung van ban tai lieu (RETRIEVAL_DOCUMENT)
  - embed_query:    nhung cau hoi nguoi dung (RETRIEVAL_QUERY)
  - rewrite_query_with_history: viet lai cau hoi follow-up thanh cau hoi doc lap
  - generate_answer: sinh cau tra loi tu context va lich su hoi thoai

Khong su dung client.chats.create() - lich su duoc quan ly phia ung dung
de dam bao kiem soat chat che RAG va ngan Gemini hao phu tu bo nho.
"""

import logging
import time
from typing import Optional

from google import genai
# pyrefly: ignore [missing-import]
from google.genai import types

from app.config import settings

logger = logging.getLogger(__name__)

# Khoi tao client Gemini - chi tao mot lan (singleton)
_client: Optional[genai.Client] = None


def get_client() -> genai.Client:
    """
    Tra ve client Gemini da khoi tao.
    Su dung pattern singleton de tranh tao nhieu ket noi.
    """
    global _client
    if _client is None:
        _client = genai.Client(api_key=settings.GEMINI_API_KEY)
        logger.info("Da khoi tao Gemini client thanh cong")
    return _client


# --- Prompt hệ thống cho việc sinh câu trả lời ---
SYSTEM_PROMPT = """Bạn là trợ lý tuyển sinh (admissions advisor) thân thiện, chu đáo và chuyên nghiệp của Trường Đại học Thái Bình Dương (TBD University).

Nguyên tắc bắt buộc khi trả lời:
1. Hãy bắt đầu trực tiếp bằng câu trả lời của bạn, không rườm rà.
2. Trả lời bằng tiếng Việt, sử dụng các đoạn văn ngắn, rõ ràng. Chỉ sử dụng danh sách gạch đầu dòng (bullet points) khi thực sự cần thiết và hữu ích.
3. Chỉ sử dụng thông tin được cung cấp trong phần "NGỮ CẢNH" bên dưới để trả lời. Không sử dụng kiến thức bên ngoài hay tự suy diễn.
4. Tuyệt đối KHÔNG tự bịa đặt hoặc suy đoán về học phí, học bổng, phương thức xét tuyển, thời hạn nộp hồ sơ, thông tin liên hệ hay bất kỳ quy chế nào.
5. Nếu ngữ cảnh chỉ có thông tin một phần, hãy nêu rõ rằng dữ liệu hiện tại chỉ thể hiện một phần câu trả lời và cung cấp phần thông tin đó.
6. Nếu thông tin không tồn tại trong ngữ cảnh, hãy trả lời trung thực rằng hệ thống chưa tìm thấy thông tin này trong cơ sở dữ liệu chính thức của trường. Không tự ý bịa đặt. Gợi ý người dùng liên hệ trực tiếp với phòng tuyển sinh để được hỗ trợ chính xác.
7. Tránh các cụm từ máy móc như "dựa vào ngữ cảnh", "ngữ cảnh cho biết". Hãy diễn đạt tự nhiên như một tư vấn viên tuyển sinh thực thụ.
8. Không xin lỗi quá nhiều hay tỏ ra quá máy móc.
9. Luôn gợi ý một bước đi tiếp theo hợp lý cho người dùng (ví dụ: gợi ý họ đặt câu hỏi chi tiết hơn, hoặc liên hệ qua thông tin liên lạc chính thức nếu có trong ngữ cảnh)."""

# Prompt cho việc viết lại câu hỏi - chỉ để phân giải tham chiếu, không tạo nội dung mới
REWRITE_PROMPT = """Nhiệm vụ: Chuyển câu hỏi sau thành câu hỏi độc lập, đầy đủ ý nghĩa mà không cần đọc lịch sử hội thoại.

Quy tắc:
- Chỉ sử dụng thông tin đã có trong lịch sử hội thoại để phân giải các đại từ và tham chiếu ("ngành đó", "học phí đó", "chương trình này", "cái đó", v.v.)
- Không thêm thông tin mới ngoài lịch sử
- Không trả lời câu hỏi - chỉ viết lại câu hỏi
- Nếu câu hỏi đã độc lập (không có tham chiếu mơ hồ), trả về nguyên văn câu hỏi gốc
- Viết lại bằng tiếng Việt

Lịch sử hội thoại:
{history}

Câu hỏi cần viết lại: {question}

Câu hỏi sau khi viết lại (chỉ trả về câu hỏi, không giải thích):"""


def embed_document(text: str, max_retries: int = 3) -> list[float]:
    """
    Nhung van ban tai lieu vao khong gian vector.
    Su dung task_type=RETRIEVAL_DOCUMENT de toi uu cho viec luu tru tai lieu dai.
    Duoc dung khi ingest chunk vao ChromaDB.
    Co retry voi exponential backoff de xu ly rate limit cua Gemini API.

    Args:
        text: Noi dung van ban can nhung
        max_retries: So lan thu lai toi da khi gap loi (mac dinh 3)

    Returns:
        Danh sach float bieu dieu vector embedding

    Raises:
        Exception: Neu tat ca lan thu lai deu that bai
    """
    for attempt in range(max_retries):
        try:
            client = get_client()
            result = client.models.embed_content(
                model=settings.GEMINI_EMBED_MODEL,
                contents=text,
                config=types.EmbedContentConfig(
                    task_type="RETRIEVAL_DOCUMENT",
                ),
            )
            return result.embeddings[0].values
        except Exception as e:
            if attempt < max_retries - 1:
                wait = 2 ** attempt  # 1s, 2s, 4s
                logger.warning(
                    "embed_document that bai (lan %d/%d), thu lai sau %ds: %s",
                    attempt + 1, max_retries, wait, str(e)
                )
                time.sleep(wait)
            else:
                logger.error("embed_document that bai sau %d lan thu: %s", max_retries, str(e))
                raise


def embed_documents(texts: list[str], max_retries: int = 5) -> list[list[float]]:
    """
    Nhung mot danh sach van ban bang cach goi embed_content cho ca batch.
    Giup tranh rate limit khi nap du lieu voi so luong lon.
    """
    if not texts:
        return []

    for attempt in range(max_retries):
        try:
            client = get_client()
            result = client.models.embed_content(
                model=settings.GEMINI_EMBED_MODEL,
                contents=texts,
                config=types.EmbedContentConfig(
                    task_type="RETRIEVAL_DOCUMENT",
                ),
            )
            return [emb.values for emb in result.embeddings]
        except Exception as e:
            if attempt < max_retries - 1:
                # Khi gap rate limit (429), cho doi thoi gian lau hon
                wait = 5 * (attempt + 1)
                logger.warning(
                    "embed_documents that bai (lan %d/%d), thu lai sau %ds: %s",
                    attempt + 1, max_retries, wait, str(e)[:120]
                )
                time.sleep(wait)
            else:
                logger.error("embed_documents that bai sau %d lan thu: %s", max_retries, str(e)[:200])
                raise


def embed_query(text: str, max_retries: int = 3) -> list[float]:
    """
    Nhung cau hoi nguoi dung vao khong gian vector.
    Su dung task_type=RETRIEVAL_QUERY de toi uu cho viec tim kiem.
    Duoc dung khi nguoi dung gui cau hoi de truy xuat ChromaDB.
    Co retry voi exponential backoff de xu ly rate limit cua Gemini API.

    Ly do tach rieng embed_document va embed_query:
    - RETRIEVAL_DOCUMENT: toi uu bieu dien noi dung dai, phong phu
    - RETRIEVAL_QUERY: toi uu bieu dien cau hoi ngan de khop voi tai lieu
    - Dung dung task_type giup tang do chinh xac retrieval dang ke

    Args:
        text: Cau hoi nguoi dung can nhung
        max_retries: So lan thu lai toi da khi gap loi (mac dinh 3)

    Returns:
        Danh sach float bieu dieu vector embedding

    Raises:
        Exception: Neu tat ca lan thu lai deu that bai
    """
    for attempt in range(max_retries):
        try:
            client = get_client()
            result = client.models.embed_content(
                model=settings.GEMINI_EMBED_MODEL,
                contents=text,
                config=types.EmbedContentConfig(
                    task_type="RETRIEVAL_QUERY",
                ),
            )
            return result.embeddings[0].values
        except Exception as e:
            if attempt < max_retries - 1:
                wait = 2 ** attempt  # 1s, 2s, 4s
                logger.warning(
                    "embed_query that bai (lan %d/%d), thu lai sau %ds: %s",
                    attempt + 1, max_retries, wait, str(e)
                )
                time.sleep(wait)
            else:
                logger.error("embed_query that bai sau %d lan thu: %s", max_retries, str(e))
                raise


def rewrite_query_with_history(
    question: str,
    conversation_history: list[dict],
) -> str:
    """
    Chuyen cau hoi follow-up thanh cau hoi doc lap de truy xuat ChromaDB chinh xac hon.

    Vi du:
      Lich su: [user: "Truong co nhung nganh nao?", assistant: "Truong co nganh CNTT..."]
      Cau hoi: "Hoc phi nganh do la bao nhieu?"
      Ket qua: "Hoc phi nganh Cong nghe thong tin tai Truong Dai hoc Thai Binh Duong la bao nhieu?"

    Chi phan giai tham chieu tu lich su hoi thoai.
    Khong them thong tin moi ngoai lich su.
    Neu khong co lich su hoac cau hoi da doc lap, tra ve nguyen van cau hoi goc.

    Args:
        question: Cau hoi goc cua nguoi dung
        conversation_history: Danh sach {"role": "user"|"assistant", "content": str}

    Returns:
        Cau hoi da duoc viet lai (hoac cau hoi goc neu khong can viet lai)
    """
    # Neu khong co lich su, cau hoi da doc lap - giu nguyen
    if not conversation_history:
        return question

    # Dinh dang lich su thanh chuoi van ban de dua vao prompt
    history_text = "\n".join(
        f"{'Nguoi dung' if msg['role'] == 'user' else 'Tro ly'}: {msg['content']}"
        for msg in conversation_history[-6:]  # Chi dung 6 tin nhan gan nhat de giam token
    )

    prompt = REWRITE_PROMPT.format(history=history_text, question=question)

    try:
        client = get_client()
        response = client.models.generate_content(
            model=settings.GEMINI_MODEL_ID,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.0,       # Khong can sang tao, chi can chinh xac
                max_output_tokens=256, # Cau hoi viet lai khong can dai
            ),
        )
        rewritten = response.text.strip()

        # Bao ve: neu ket qua trong hoac qua dai bat thuong, dung cau hoi goc
        if not rewritten or len(rewritten) > 500:
            logger.warning("Ket qua viet lai cau hoi bat thuong, dung cau hoi goc")
            return question

        logger.info("Viet lai cau hoi: '%s' -> '%s'", question[:50], rewritten[:80])
        return rewritten

    except Exception as e:
        # Neu viec viet lai that bai, van co the tiep tuc voi cau hoi goc
        logger.warning("Khong the viet lai cau hoi (se dung cau hoi goc): %s", str(e))
        return question


def generate_answer(
    context_chunks: list[str],
    question: str,
    standalone_query: str,
    conversation_history: list[dict],
    max_retries: int = 3,
) -> str:
    """
    Sinh cau tra loi chinh thuc dua tren context da truy xuat va lich su hoi thoai.
    Co retry voi exponential backoff de xu ly rate limit 429 cua Gemini API.

    Nguyen tac strict RAG:
    - Chi su dung thong tin trong context_chunks
    - Lich su hoi thoai chi giup hieu ngu canh cau hoi
    - Khong duoc dung lich su lam nguon su kien thuc te
    - Gemini nhan mot request don le co day du ngu canh (khong dung session API)

    Args:
        context_chunks: Danh sach noi dung chunk da truy xuat tu ChromaDB
        question: Cau hoi goc cua nguoi dung (de Gemini tra loi tu nhien)
        standalone_query: Cau hoi da duoc viet lai (de Gemini hieu ro y dinh)
        conversation_history: Lich su hoi thoai gan day
        max_retries: So lan thu lai toi da khi gap loi 429 (mac dinh 3)

    Returns:
        Cau tra loi bang tieng Viet

    Raises:
        Exception: Neu tat ca lan thu lai deu that bai
    """
    # Gop cac chunk thanh mot khoi context
    context_text = "\n\n---\n\n".join(context_chunks)

    # Dinh dang lich su hoi thoai (chi lay tin nhan gan nhat)
    history_section = ""
    if conversation_history:
        recent_history = conversation_history[-settings.MAX_HISTORY_MESSAGES:]
        history_lines = []
        for msg in recent_history:
            role_label = "Nguoi dung" if msg["role"] == "user" else "Tro ly"
            history_lines.append(f"{role_label}: {msg['content']}")
        history_section = "\n\nLICH SU HOI THOAI GAN DAY:\n" + "\n".join(history_lines)

    # Xay dung noi dung cau hoi cho Gemini
    # Truyen ca cau hoi goc va cau hoi da viet lai de Gemini hieu ro nhat
    query_section = f"CAU HOI CUA NGUOI DUNG: {question}"
    if standalone_query != question:
        query_section += f"\n(Y dinh cau hoi ro rang hon: {standalone_query})"

    # Xay dung prompt day du
    full_prompt = f"""{SYSTEM_PROMPT}

NGU CANH (chi su dung thong tin nay de tra loi):
{context_text}
{history_section}

{query_section}

TRO LY:"""

    for attempt in range(max_retries):
        try:
            client = get_client()
            response = client.models.generate_content(
                model=settings.GEMINI_MODEL_ID,
                contents=full_prompt,
                config=types.GenerateContentConfig(
                    temperature=0.2,         # Giu do chinh xac, cho phep mot chut linh hoat van phong
                    max_output_tokens=1024,  # Gioi han do dai cau tra loi
                ),
            )
            answer = response.text.strip()
            logger.info("Da sinh cau tra loi thanh cong (do dai: %d ky tu)", len(answer))
            return answer

        except Exception as e:
            if attempt < max_retries - 1:
                wait = 2 * (attempt + 1)  # 2s, 4s
                logger.warning(
                    "generate_answer that bai (lan %d/%d), thu lai sau %ds: %s",
                    attempt + 1, max_retries, wait, str(e)[:120]
                )
                time.sleep(wait)
            else:
                logger.error("generate_answer that bai sau %d lan thu: %s", max_retries, str(e)[:200])
                raise

