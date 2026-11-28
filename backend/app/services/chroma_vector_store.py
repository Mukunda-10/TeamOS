"""Persistent local Chroma implementation of the pluggable vector contract."""
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
from uuid import UUID

from langchain_chroma import Chroma
from langchain_ollama import OllamaEmbeddings

from app.core.config import settings
from app.services.vector_store import VectorCandidate


class ChromaVectorStore:
    def __init__(self, persist_directory: str | Path, base_url: str,
                 embedding_model: str, collection_name: str = "teamos_rag",
                 embedding_function=None):
        path = Path(persist_directory)
        if not path.is_absolute():
            path = Path(__file__).resolve().parents[2] / path
        path.mkdir(parents=True, exist_ok=True)
        embeddings = embedding_function or OllamaEmbeddings(model=embedding_model, base_url=base_url)
        version = sha256(embedding_model.encode("utf-8")).hexdigest()[:12]
        self._collection_name = f"{collection_name}_{version}"
        self._path = path
        self._embeddings = embeddings
        self._stores: dict[str, Chroma] = {}
        self._store_for(self._collection_name)

    def _store_for(self, collection_name: str) -> Chroma:
        store = self._stores.get(collection_name)
        if store is None:
            store = Chroma(collection_name=collection_name, embedding_function=self._embeddings,
                persist_directory=str(self._path))
            self._stores[collection_name] = store
        return store

    def search(self, query: str, organization_id: UUID, source_ids: set[UUID],
               limit: int) -> list[VectorCandidate]:
        if not source_ids or limit <= 0:
            return []
        # Chroma applies tenant/source metadata only as a candidate filter. The SQL
        # service still treats every result as untrusted and rechecks its ACL/version.
        source_values = sorted(str(value) for value in source_ids)
        matches: list[VectorCandidate] = []
        batch_size = 500
        for offset in range(0, len(source_values), batch_size):
            source_batch = source_values[offset:offset + batch_size]
            where = {"$and": [
                {"organization_id": {"$eq": str(organization_id)}},
                {"source_id": {"$in": source_batch}},
            ]}
            rows = self._store_for(self._collection_name).similarity_search_with_score(
                query, k=limit, filter=where)
            for document, distance in rows:
                chunk_id = document.metadata.get("chunk_id")
                try:
                    # Chroma returns distances, not normalized relevance. Convert
                    # to a bounded higher-is-better score without assuming a metric.
                    matches.append(VectorCandidate(UUID(str(chunk_id)), 1.0 / (1.0 + max(0.0, float(distance)))))
                except (TypeError, ValueError):
                    continue
        matches.sort(key=lambda candidate: candidate.score, reverse=True)
        return matches[:limit]

    def upsert(self, chunk_id: UUID, organization_id: UUID, source_id: UUID,
               content_version: int, acl_version: int, text: str,
               permission_metadata: dict) -> str:
        vector_ref = f"{self._collection_name}::{chunk_id}"
        metadata = {
            # Store the relational ID here; the collection-prefixed reference is
            # returned separately for cleanup across embedding-model collections.
            "chunk_id": str(chunk_id),
            "organization_id": str(organization_id),
            "source_id": str(source_id),
            "source_type": str(permission_metadata.get("source_type", "unknown")),
            "content_version": int(content_version),
            "acl_version": int(acl_version),
            "permission_metadata": json.dumps(permission_metadata, sort_keys=True)[:2000],
        }
        self._store_for(self._collection_name).add_texts(
            texts=[text], metadatas=[metadata], ids=[str(chunk_id)])
        return vector_ref

    def delete(self, vector_ref: str) -> None:
        collection, separator, identifier = vector_ref.partition("::")
        if not separator:
            collection, identifier = self._collection_name, vector_ref
        self._store_for(collection).delete(ids=[identifier])


@lru_cache(maxsize=1)
def get_vector_store() -> ChromaVectorStore:
    return ChromaVectorStore(settings.chroma_persist_directory, settings.ollama_base_url,
                             settings.ollama_embedding_model)
