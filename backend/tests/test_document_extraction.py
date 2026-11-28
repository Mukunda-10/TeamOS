"""Local upload validation tests; the PDF parser dependency is exercised when installed."""
from io import BytesIO
import pytest
from docx import Document as DocxDocument

from app.services.document_extraction import InvalidDocument, validate_and_extract


def _pdf_with_text(text: str) -> bytes:
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("ascii")
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream"]
    data = bytearray(b"%PDF-1.4\n"); offsets = [0]
    for index, body in enumerate(objects, start=1):
        offsets.append(len(data)); data.extend(f"{index} 0 obj\n".encode() + body + b"\nendobj\n")
    xref_offset = len(data); data.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]: data.extend(f"{offset:010d} 00000 n \n".encode())
    data.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode())
    return bytes(data)


def test_extracts_utf8_text_and_ignores_supplied_mime() -> None:
    name, mime, text = validate_and_extract("../notes.TXT", b"\xef\xbb\xbfHello TeamOS\n", 1024)
    assert name == "notes.TXT"
    assert mime == "text/plain"
    assert text == "Hello TeamOS"


def test_extracts_docx_from_document_xml() -> None:
    payload = BytesIO()
    source = DocxDocument()
    source.add_paragraph("Local plan")
    table = source.add_table(rows=1, cols=1)
    table.cell(0, 0).text = "Milestone one"
    source.save(payload)
    name, mime, text = validate_and_extract("plan.docx", payload.getvalue(), 100_000)
    assert name == "plan.docx"
    assert mime.startswith("application/vnd.openxmlformats-officedocument")
    assert text == "Local plan\nMilestone one"


def test_extracts_real_pdf_text_from_pdf_bytes() -> None:
    name, mime, text = validate_and_extract("brief.pdf", _pdf_with_text("Amber release code SAPPHIRE-481"), 20_000)
    assert name == "brief.pdf"
    assert mime == "application/pdf"
    assert "SAPPHIRE-481" in text


@pytest.mark.parametrize("name,payload", [
    ("file.exe", b"not a document"),
    ("file.pdf", b"not a PDF"),
    ("file.txt", b"\xff"),
    ("empty.txt", b"   "),
    ("too-big.txt", b"12345"),
])
def test_rejects_invalid_or_oversized_file(name: str, payload: bytes) -> None:
    with pytest.raises(InvalidDocument):
        validate_and_extract(name, payload, 4)


def test_pdf_parser_is_real_dependency_not_a_fake_fallback() -> None:
    pytest.importorskip("pypdf")
    with pytest.raises(InvalidDocument):
        validate_and_extract("bad.pdf", b"%PDF-1.7\nnot a valid PDF", 1024)
