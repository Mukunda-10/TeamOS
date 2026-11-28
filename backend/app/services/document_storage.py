"""Pluggable document content storage; local filesystem provider for development."""
from pathlib import Path
from typing import Protocol
from uuid import uuid4

from app.core.config import settings

BACKEND_ROOT = Path(__file__).resolve().parents[2]


class DocumentStorageError(Exception):
    """Document content storage is unavailable or returned invalid data."""


class DocumentContentStore(Protocol):
    def put(self, content: str) -> str: ...
    def get(self, storage_key: str) -> str: ...
    def delete(self, storage_key: str) -> None: ...
    def put_file(self, content: bytes, extension: str) -> str: ...
    def get_file(self, storage_key: str) -> bytes: ...
    def delete_file(self, storage_key: str) -> None: ...


class LocalDocumentContentStore:
    """Store immutable content versions under generated, root-confined keys."""

    def __init__(self, root: Path | None = None):
        if root is not None:
            selected_root = root
        elif settings.document_storage_dir:
            selected_root = Path(settings.document_storage_dir).expanduser()
        else:
            selected_root = BACKEND_ROOT / ".local_storage" / "documents"
        self.root = selected_root.resolve()

    def _path(self, key: str) -> Path:
        candidate = (self.root / key).resolve()
        if candidate.parent != self.root or candidate.name != key or not key.endswith(".txt"):
            raise DocumentStorageError("invalid storage key")
        return candidate

    def _file_path(self, key: str) -> Path:
        candidate = (self.root / "files" / key).resolve()
        if candidate.parent != (self.root / "files").resolve() or candidate.name != key:
            raise DocumentStorageError("invalid file storage key")
        return candidate

    def put(self, content: str) -> str:
        key = f"{uuid4().hex}.txt"
        path = self._path(key)
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            temp = path.with_suffix(".tmp")
            temp.write_text(content, encoding="utf-8", newline="")
            temp.replace(path)
            return key
        except OSError:
            raise DocumentStorageError from None

    def get(self, storage_key: str) -> str:
        try:
            return self._path(storage_key).read_text(encoding="utf-8")
        except OSError:
            raise DocumentStorageError from None

    def delete(self, storage_key: str) -> None:
        try:
            self._path(storage_key).unlink(missing_ok=True)
        except OSError:
            raise DocumentStorageError from None

    def put_file(self, content: bytes, extension: str) -> str:
        if extension not in {".pdf", ".docx", ".txt"}:
            raise DocumentStorageError("unsupported file extension")
        key = f"{uuid4().hex}{extension}"
        path = self._file_path(key)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temp = path.with_suffix(path.suffix + ".tmp")
            temp.write_bytes(content)
            temp.replace(path)
            return key
        except OSError:
            raise DocumentStorageError from None

    def get_file(self, storage_key: str) -> bytes:
        try:
            return self._file_path(storage_key).read_bytes()
        except OSError:
            raise DocumentStorageError from None

    def delete_file(self, storage_key: str) -> None:
        try:
            self._file_path(storage_key).unlink(missing_ok=True)
        except OSError:
            raise DocumentStorageError from None


def get_document_store() -> DocumentContentStore:
    # Implementation code depends on this protocol, so cloud/object storage can be
    # selected later without changing domain or authorization logic.
    return LocalDocumentContentStore()
