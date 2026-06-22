"""
Module quan ly ChromaDB vector database.
Luu tru, truy xuat va quan ly cac chunk van ban da duoc nhung (embedded).

Cau hinh ChromaDB:
- Persistent storage: luu du lieu ra dia (khong mat khi khoi dong lai)
- Cosine distance (hnsw:space = cosine): phu hop voi Gemini embedding
- Custom embedding function: goi embed_document() va embed_query() tu gemini_client

Uu tiem duplicate prevention:
1. Truoc khi insert, lay danh sach chunk_id da ton tai
2. Chi insert cac chunk co ID chua ton tai
3. ChromaDB upsert lam safety net thu hai
"""

import logging
import time
from typing import Optional

# pyrefly: ignore [missing-import]
import chromadb

# pyrefly: ignore [missing-import]
from chromadb import Collection, PersistentClient

from app.config import settings
from app.gemini_client import embed_document, embed_query, embed_documents

logger = logging.getLogger(__name__)

# Singleton ChromaDB client
_chroma_client: Optional[PersistentClient] = None
_collection: Optional[Collection] = None


def get_client() -> PersistentClient:
    """
    Tra ve ChromaDB PersistentClient da khoi tao.
    Du lieu duoc luu tai duong dan CHROMA_PERSIST_DIR trong settings.
    """
    global _chroma_client
    if _chroma_client is None:
        _chroma_client = chromadb.PersistentClient(path=str(settings.chroma_persist_path))
        logger.info("Da ket noi ChromaDB tai: %s", str(settings.chroma_persist_path))
    return _chroma_client


def get_collection() -> Collection:
    """
    Tra ve collection ChromaDB.
    Tao moi neu chua ton tai, voi cau hinh cosine distance.

    Cosine distance duoc chon vi:
    - Gemini embedding tao ra vector don vi (normalized)
    - Cosine distance phu hop hon Euclidean cho van ban
    - Nhat quan voi RELEVANCE_DISTANCE_THRESHOLD trong settings
    """
    global _collection
    if _collection is None:
        client = get_client()
        _collection = client.get_or_create_collection(
            name=settings.COLLECTION_NAME,
            # Su dung cosine distance cho HNSW index
            metadata={"hnsw:space": "cosine"},
        )
        logger.info(
            "Da lay collection '%s' (so luong hien tai: %d)",
            settings.COLLECTION_NAME,
            _collection.count(),
        )
    return _collection


def add_documents(chunks: list[dict], rebuild: bool = False) -> dict:
    """
    Nhung va them cac chunk vao ChromaDB.
    Tu dong bo qua cac chunk da ton tai va khong thay doi noi dung (duplicate prevention).

    Args:
        chunks: Danh sach chunk dict chua content, metadata, chunk_id
        rebuild: Neu True, xoa collection cu va nap lai tu dau

    Returns:
        Dict chua thong ke: {"added": int, "skipped": int, "failed": int}
    """
    if not chunks:
        return {"added": 0, "skipped": 0, "failed": 0}

    if rebuild:
        logger.info("Chế độ Rebuild: Tiến hành xóa toàn bộ collection trước khi nạp.")
        try:
            clear_collection()
        except Exception as e:
            logger.error("Lỗi khi xóa collection trong chế độ Rebuild: %s", str(e))

    collection = get_collection()
    stats = {"added": 0, "skipped": 0, "failed": 0}

    # Lay danh sach ID va content_hash dang co san trong DB (neu khong phai rebuild)
    existing_hashes: dict[str, str] = {}
    if not rebuild:
        try:
            existing_result = collection.get(include=["metadatas"])
            if existing_result and existing_result.get("ids"):
                for i, doc_id in enumerate(existing_result["ids"]):
                    meta = existing_result["metadatas"][i] if existing_result.get("metadatas") else None
                    existing_hashes[doc_id] = meta.get("content_hash", "") if meta else ""
        except Exception as e:
            logger.warning("Khong the lay danh sach ID va content_hash hien co: %s", str(e))

    # Loc chunk moi (chua tung nap hoac da thay doi content_hash)
    new_chunks = []
    skipped_count = 0
    for chunk in chunks:
        cid = chunk["chunk_id"]
        chash = chunk.get("content_hash", "")
        if not rebuild and cid in existing_hashes and existing_hashes[cid] == chash:
            skipped_count += 1
        else:
            new_chunks.append(chunk)

    stats["skipped"] = skipped_count

    if skipped_count > 0:
        logger.info("Bo qua %d chunk trung lap co san trong database", skipped_count)

    if not new_chunks:
        logger.info("Khong co chunk moi nao can nap")
        return stats

    # Nhung va them theo batch (moi batch 30 chunks de tranh loi payload va rate limit)
    batch_size = 30
    for i in range(0, len(new_chunks), batch_size):
        batch = new_chunks[i:i + batch_size]
        try:
            texts = [c["content"] for c in batch]
            # Goi nhung tat ca texts cua batch cung mot luc
            embeddings = embed_documents(texts)
            
            ids = [c["chunk_id"] for c in batch]
            documents = [c["content"] for c in batch]
            metadatas = []
            
            for chunk in batch:
                metadata = {
                    "source": chunk.get("source", ""),
                    "source_type": chunk.get("source_type", "file"),
                    "title": chunk.get("title", ""),
                    "section": chunk.get("section", ""),
                    "ingested_at": chunk.get("ingested_at", ""),
                    "source_priority": int(chunk.get("source_priority", 3)),
                    "content_hash": chunk.get("content_hash", ""),
                    "local_path": chunk.get("local_path", "") or "",
                    "original_url": chunk.get("original_url", "") or "",
                }
                metadatas.append(metadata)
                
            # Upsert ca batch vao ChromaDB
            collection.upsert(
                ids=ids,
                embeddings=embeddings,
                documents=documents,
                metadatas=metadatas,
            )
            stats["added"] += len(batch)
            logger.info("Da nap thanh cong batch chunks tu %d den %d", i, i + len(batch))
            
        except Exception as e:
            logger.error("Loi khi them batch chunks tu %d den %d: %s", i, i + min(batch_size, len(new_chunks)-i), str(e))
            stats["failed"] += len(batch)

    logger.info(
        "Ket qua ingest: %d chunk moi duoc nap, %d trung lap bo qua, %d that bai",
        stats["added"],
        stats["skipped"],
        stats["failed"],
    )
    return stats


def query_similar_with_metrics(question_text: str, n_results: int = None) -> tuple[list[dict], dict]:
    """
    Truy xuat cac chunk tuong tu voi cau hoi nguoi dung.
    Su dung embed_query() (RETRIEVAL_QUERY) de nhu kieu phuc vu tim kiem.

    Args:
        question_text: Cau hoi da duoc viet lai (standalone_query) tu rag_pipeline
        n_results: So luong chunk toi da tra ve (mac dinh: TOP_K_RESULTS)

    Returns:
        Tuple gom danh sach chunk va metrics thoi gian embedding/vector search.
        Tra ve list rong neu collection trong hoac khong tim thay ket qua
    """
    metrics = {"embedding_ms": 0, "vector_search_ms": 0}
    if n_results is None:
        n_results = settings.TOP_K_RESULTS

    collection = get_collection()

    # Kiem tra collection co du lieu khong
    count = collection.count()
    if count == 0:
        logger.warning("Vector database dang trong - chua co du lieu nao duoc ingest")
        return [], metrics

    try:
        # Nhung cau hoi voi RETRIEVAL_QUERY task type
        embed_start = time.perf_counter()
        query_embedding = embed_query(question_text)
        metrics["embedding_ms"] = int((time.perf_counter() - embed_start) * 1000)

        # Truy xuat tu ChromaDB
        search_start = time.perf_counter()
        results = collection.query(
            query_embeddings=[query_embedding],
            n_results=min(n_results, count),  # Khong query nhieu hon so luong co
            include=["documents", "metadatas", "distances"],
        )
        metrics["vector_search_ms"] = int((time.perf_counter() - search_start) * 1000)

        if not results or not results.get("ids") or not results["ids"][0]:
            return [], metrics

        # Dinh dang ket qua
        chunks = []
        for i, doc_id in enumerate(results["ids"][0]):
            chunks.append({
                "content": results["documents"][0][i],
                "metadata": results["metadatas"][0][i],
                "distance": results["distances"][0][i],
                "chunk_id": doc_id,
            })

        return chunks, metrics

    except Exception as e:
        logger.error("Loi khi truy xuat ChromaDB: %s", str(e))
        return [], metrics


def query_similar(question_text: str, n_results: int = None) -> list[dict]:
    """
    Backward-compatible wrapper cho cac noi goi cu.
    """
    chunks, _ = query_similar_with_metrics(question_text, n_results)
    return chunks


def clear_collection() -> None:
    """
    Xoa toan bo du lieu trong collection va khoi tao lai collection moi.
    Duoc dung khi thuc hien rebuild index.
    """
    global _collection
    client = get_client()

    try:
        # Xoa collection cu
        client.delete_collection(name=settings.COLLECTION_NAME)
        logger.info("Da xoa collection '%s'", settings.COLLECTION_NAME)
    except Exception:
        pass  # Neu collection chua ton tai, khong sao

    # Tao lai collection moi voi cosine distance
    _collection = client.create_collection(
        name=settings.COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )
    logger.info("Da tao lai collection '%s' voi cosine distance", settings.COLLECTION_NAME)


def get_stats() -> dict:
    """
    Lay thong ke co ban cua vector database.
    Dung cho health check endpoint.

    Returns:
        Dict chua: count (so luong chunk), collection_name
    """
    try:
        collection = get_collection()
        return {
            "count": collection.count(),
            "collection_name": settings.COLLECTION_NAME,
        }
    except Exception as e:
        logger.error("Loi khi lay thong ke ChromaDB: %s", str(e))
        return {"count": 0, "collection_name": settings.COLLECTION_NAME}
