"""AI request and response schemas."""
from uuid import UUID
from pydantic import BaseModel, Field


class AIQueryRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    limit: int = Field(default=8, ge=1, le=20)


class AISourceReference(BaseModel):
    source_type: str
    source_id: UUID


class AIQueryResponse(BaseModel):
    answer: str
    sources: list[AISourceReference]


class RagIndexResponse(BaseModel):
    source_type: str
    source_id: UUID
    indexed_chunks: int
