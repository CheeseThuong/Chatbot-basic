# -*- coding: utf-8 -*-
"""
Module tach van ban thanh cac chunk nho su dung RecursiveCharacterTextSplitter.

Ly do chon RecursiveCharacterTextSplitter thay vi tach thu cong:
- Uu tien tach tai ranh gioi ngu nghia (doan van, cau) thay vi cat tuy tien theo ky tu
- Giam nguy co chunk bi cat giua cau, mat ngu canh quan trong
- Ho tro tot tieng Viet (Unicode) va cac ngon ngu khac
- Cau hinh linh hoat qua CHUNK_SIZE va CHUNK_OVERLAP trong .env
- Phu hop voi khuyen nghi cua giang vien

Moi chunk duoc gan day du metadata de truy vet nguon goc.
"""

import logging
from datetime import datetime, timezone
from typing import Optional
# pyrefly: ignore [missing-import]
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.config import settings
from app.hasher import generate_chunk_id

logger = logging.getLogger(__name__)

# Separator duoc uu tien theo thu tu (RecursiveCharacterTextSplitter thu lan luot)
# \n\n -> \n -> . -> " " -> ""
# Dam bao tach tai ranh gioi ngu nghia lon nhat co the
SEPARATORS = ["\n\n", "\n", ".", " ", ""]


def _create_splitter() -> RecursiveCharacterTextSplitter:
    """
    Tao instance RecursiveCharacterTextSplitter voi cau hinh tu settings.
    """
    return RecursiveCharacterTextSplitter(
        chunk_size=settings.CHUNK_SIZE,        # Mac dinh 800 ky tu
        chunk_overlap=settings.CHUNK_OVERLAP,   # Mac dinh 150 ky tu chong cheo
        separators=SEPARATORS,
        length_function=len,
        is_separator_regex=False,
    )


def split_into_chunks(document: dict) -> list[dict]:
    """
    Tach mot tai lieu thanh danh sach cac chunk, moi chunk co day du metadata.

    Args:
        document: Dict chua cac truong:
            - content (str): noi dung van ban can tach
            - source (str): URL hoac duong dan file
            - source_type (str): "url" hoac "file"
            - title (str): tieu de tai lieu

    Returns:
        Danh sach cac chunk dict, moi chunk chua:
            - content, source, source_type, title, section, chunk_id, ingested_at
    """
    content = document.get("content", "").strip()
    source = document.get("source", "")
    raw_source_type = document.get("source_type", "file")
    title = document.get("title", source)

    # Map raw types to new schema types
    if raw_source_type == "url":
        source_type = "official_website"
    elif raw_source_type == "file":
        source_type = "uploaded_file"
    else:
        source_type = raw_source_type

    if not content:
        logger.warning("Tai lieu rong, bo qua: %s", source)
        return []

    splitter = _create_splitter()

    try:
        # Tach van ban thanh cac phan nho
        text_chunks = splitter.split_text(content)
    except Exception as e:
        logger.error("Loi khi tach van ban '%s': %s", source, str(e))
        return []

    if not text_chunks:
        logger.warning("Khong co chunk nao duoc tao tu: %s", source)
        return []

    # Thoi diem ingest chung cho tat ca chunk trong cung mot tai lieu
    ingested_at = document.get("ingested_at") or datetime.now(timezone.utc).isoformat()
    local_path = document.get("local_path", "")
    
    # Determine priority and original_url
    original_url = document.get("original_url") or ""
    if not original_url and source_type == "official_website":
        original_url = source
    elif not original_url and source_type == "curated_faq":
        original_url = document.get("source", "")

    if source_type == "official_website":
        source_priority = 1
    elif source_type == "curated_faq":
        if original_url and original_url.startswith("http"):
            source_priority = 1
        else:
            source_priority = 3
    elif source_type == "uploaded_file":
        source_priority = 2
    else:
        source_priority = 3

    import hashlib

    chunks = []
    for idx, chunk_text in enumerate(text_chunks):
        chunk_text = chunk_text.strip()
        if not chunk_text:
            continue

        # Tao ID xac dinh duy nhat va on dinh cho chunk nay
        chunk_id = generate_chunk_id(source=source, chunk_index=idx, content=chunk_text)

        # Trích xuất tiêu đề mục (section) từ các dòng bắt đầu bằng '#' trong chunk
        section = ""
        for line in chunk_text.split("\n"):
            line = line.strip()
            if line.startswith("#"):
                section = line.lstrip("#").strip()
                break

        # Tinh hash noi dung chunk
        content_hash = hashlib.sha256(chunk_text.encode("utf-8")).hexdigest()

        chunk = {
            "content": chunk_text,
            "source": source,
            "source_type": source_type,
            "title": title,
            "section": document.get("section") or section,
            "chunk_id": chunk_id,
            "ingested_at": ingested_at,
            "source_priority": source_priority,
            "content_hash": content_hash,
            "local_path": local_path,
            "original_url": original_url,
        }
        chunks.append(chunk)

    logger.info(
        "Da tach '%s' thanh %d chunk (CHUNK_SIZE=%d, OVERLAP=%d, priority=%d)",
        source[:60],
        len(chunks),
        settings.CHUNK_SIZE,
        settings.CHUNK_OVERLAP,
        source_priority,
    )
    return chunks


def split_documents(documents: list[dict]) -> list[dict]:
    """
    Tach nhieu tai lieu thanh danh sach chunk.
    Tien ich cho viec xu ly hang loat.

    Args:
        documents: Danh sach tai lieu da tai tu document_loader

    Returns:
        Danh sach tat ca chunk tu tat ca tai lieu
    """
    all_chunks: list[dict] = []
    for doc in documents:
        chunks = split_into_chunks(doc)
        all_chunks.extend(chunks)

    logger.info("Tong so chunk tu %d tai lieu: %d", len(documents), len(all_chunks))
    return all_chunks
