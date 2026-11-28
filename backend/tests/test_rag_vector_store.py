"""Local persistent vector adapter tests; no Ollama service or model download required."""
from hashlib import sha256
from uuid import uuid4

from app.services.chroma_vector_store import ChromaVectorStore


class DeterministicEmbeddings:
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)

    @staticmethod
    def _embed(text: str) -> list[float]:
        digest = sha256(text.lower().encode()).digest()
        return [byte / 255 for byte in digest[:16]]


def test_chroma_persistence_tenant_filter_upsert_and_delete(tmp_path) -> None:
    org_id, other_org = uuid4(), uuid4()
    source_id, other_source = uuid4(), uuid4()
    chunk_id, other_chunk = uuid4(), uuid4()
    embeddings = DeterministicEmbeddings()
    store = ChromaVectorStore(tmp_path, "unused", "test-model", embedding_function=embeddings)
    ref = store.upsert(chunk_id, org_id, source_id, 1, 1, "the project plan", {"read": True})
    store.upsert(other_chunk, other_org, other_source, 1, 1, "the project plan", {})

    assert ref.endswith(str(chunk_id))
    results = store.search("project plan", org_id, {source_id, other_source}, 10)
    assert [result.chunk_id for result in results] == [chunk_id]

    # Re-opening the adapter on disk preserves vectors and relational identifiers.
    reopened = ChromaVectorStore(tmp_path, "unused", "test-model", embedding_function=embeddings)
    assert [result.chunk_id for result in reopened.search("project plan", org_id, {source_id}, 10)] == [chunk_id]
    reopened.delete(ref)
    assert reopened.search("project plan", org_id, {source_id}, 10) == []
