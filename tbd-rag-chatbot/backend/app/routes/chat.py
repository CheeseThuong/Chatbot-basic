# -*- coding: utf-8 -*-
"""
Route xử lý câu hỏi chat: POST /api/chat
Schema request và response theo đúng Revision 4.0.
"""

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, field_validator

from app import rag_pipeline

logger = logging.getLogger(__name__)

router = APIRouter()


class ChatRequest(BaseModel):
    """Schema request cho endpoint chat."""

    question: str
    conversation_id: str | None = None

    @field_validator("question")
    @classmethod
    def question_must_not_be_empty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Câu hỏi không được để trống")
        if len(v) > 2000:
            raise ValueError("Câu hỏi quá dài (tối đa 2000 ký tự)")
        return v


class PerformanceSchema(BaseModel):
    """Schema cho thong ke hieu nang."""
    total_ms: int
    gemini_called: bool
    rewrite_called: bool
    faq_matched: bool
    cache_hit: bool
    embedding_ms: int
    vector_search_ms: int
    generation_ms: int
    intent: str
    search_strategy: str
    rewritten_query: str | None = None


class SourceSchema(BaseModel):
    """Schema cho một nguồn trích dẫn cục bộ hoặc website."""
    title: str
    source: str
    source_type: str  # "official_website" | "curated_faq" | "uploaded_file"
    snippet: str
    distance: float
    original_url: str | None = None
    local_path: str | None = None


class ChatResponse(BaseModel):
    """Schema response cho endpoint chat (Revision 5.2.1)."""
    answer: str
    sources: list[SourceSchema]
    has_context: bool
    retrieved_count: int
    conversation_id: str
    answer_type: str  # "greeting" | "clarification" | "faq_direct" | "rag_generated" | "fallback" | "error"
    performance: PerformanceSchema


@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest) -> ChatResponse:
    """
    Xu ly cau hoi nguoi dung va tra ve cau tra loi tu RAG pipeline.

    Luong xu ly:
    1. Nhan cau hoi + conversation_id (tuy chon)
    2. Goi rag_pipeline.run() (async) de xu ly toan bo luong RAG
    3. Tra ve cau tra loi kem nguon trich dan, performance metrics, va answer_type.
    """
    logger.info(
        "Nhan cau hoi chat | conversation: %s | cau hoi: '%s'",
        request.conversation_id or "moi",
        request.question[:80],
    )

    try:
        result = await rag_pipeline.run(
            question=request.question,
            conversation_id=request.conversation_id,
        )
    except RuntimeError as e:
        logger.error("Loi cau hinh khi xu ly chat: %s", str(e))
        raise HTTPException(status_code=503, detail=str(e))
    except Exception as e:
        logger.error("Loi khong xac dinh khi xu ly chat: %s", str(e))
        raise HTTPException(
            status_code=500,
            detail="Loi he thong. Vui long thu lai sau.",
        )

    # Đảm bảo trả về đúng cấu trúc SourceSchema
    formatted_sources = []
    for s in result["sources"]:
        formatted_sources.append(
            SourceSchema(
                title=s["title"],
                source=s["source"],
                source_type=s["source_type"],
                snippet=s["snippet"],
                distance=float(s.get("distance", 0.0) or 0.0),
                original_url=s.get("original_url"),
                local_path=s.get("local_path")
            )
        )

    return ChatResponse(
        answer=result["answer"],
        sources=formatted_sources,
        has_context=result["has_context"],
        retrieved_count=result["retrieved_count"],
        conversation_id=result["conversation_id"],
        answer_type=result["answer_type"],
        performance=PerformanceSchema(**result["performance"]),
    )
