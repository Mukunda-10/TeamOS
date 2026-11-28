"""Validate supported uploads and extract local text without trusting MIME headers."""
from io import BytesIO
from pathlib import PurePath
import zipfile
from docx import Document as DocxDocument


class InvalidDocument(ValueError):
    pass


MAX_EXTRACTED_BYTES = 2_000_000  # Matches the existing document content store limit.


def validate_and_extract(filename: str, content: bytes, max_bytes: int) -> tuple[str, str, str]:
    safe_name = PurePath(filename.replace("\\", "/")).name
    suffix = PurePath(safe_name).suffix.lower()
    if suffix not in {".pdf", ".docx", ".txt"}:
        raise InvalidDocument("Only PDF, DOCX and TXT files are supported.")
    if not content or len(content) > max_bytes:
        raise InvalidDocument("The file is empty or exceeds the upload limit.")

    try:
        if suffix == ".txt":
            if b"\x00" in content:
                raise InvalidDocument("The TXT file is not valid UTF-8 text.")
            text = content.decode("utf-8-sig")
            mime = "text/plain"
        elif suffix == ".pdf":
            if not content.startswith(b"%PDF-"):
                raise InvalidDocument("The file content does not match PDF format.")
            from pypdf import PdfReader
            reader = PdfReader(BytesIO(content), strict=True)
            if reader.is_encrypted:
                raise InvalidDocument("Encrypted PDFs are not supported.")
            pages = []
            for page in reader.pages:
                extracted = page.extract_text() or ""
                if len(extracted) > MAX_EXTRACTED_BYTES:
                    raise InvalidDocument("Extracted document text exceeds the supported limit.")
                pages.append(extracted)
            text = "\n\n".join(pages)
            mime = "application/pdf"
        else:
            if not content.startswith(b"PK\x03\x04"):
                raise InvalidDocument("The file content does not match DOCX format.")
            with zipfile.ZipFile(BytesIO(content)) as archive:
                info = archive.getinfo("word/document.xml")
                if info.file_size > MAX_EXTRACTED_BYTES * 4:
                    raise InvalidDocument("Extracted document text exceeds the supported limit.")
            word_document = DocxDocument(BytesIO(content))
            pieces = [paragraph.text for paragraph in word_document.paragraphs if paragraph.text.strip()]
            for table in word_document.tables:
                pieces.extend(cell.text for row in table.rows for cell in row.cells if cell.text.strip())
            text = "\n".join(pieces)
            mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    except InvalidDocument:
        raise
    except Exception:
        # Parser errors may reveal internal details; expose only a validation error.
        raise InvalidDocument("The file is invalid or could not be read.") from None
    text = "\n".join(line.rstrip() for line in text.replace("\x00", "").splitlines()).strip()
    if not text:
        raise InvalidDocument("The file contains no extractable text.")
    if len(text.encode("utf-8")) > MAX_EXTRACTED_BYTES:
        raise InvalidDocument("Extracted document text exceeds the supported limit.")
    return safe_name[:255], mime, text
