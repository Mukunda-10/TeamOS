"""Provider-neutral vector-storage contract.

Implementations return metadata candidates only. Authorization and content hydration
remain in the relational RAG service; the provider is never an ACL authority.
"""
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True)
class VectorCandidate:
    chunk_id: UUID
    score: float


class VectorStore(Protocol):
    def search(self, query: str, organization_id: UUID, source_ids: set[UUID],
               limit: int) -> list[VectorCandidate]: ...

    def upsert(self, chunk_id: UUID, organization_id: UUID, source_id: UUID,
               content_version: int, acl_version: int, text: str,
               permission_metadata: dict) -> str: ...

    def delete(self, vector_ref: str) -> None: ...
