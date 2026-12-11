"""Bad-input PDFs, generated instead of read from break/ (git-ignored, so CI
never had them: 7 tests failed there from 2026-11-30 to 2026-12-11)."""
import io
from pathlib import Path

from pypdf import PdfWriter

SAMPLES = Path(__file__).resolve().parent.parent / "samples" / "invoices"


def not_a_pdf() -> bytes:
    return b"hello\n"


def oversized_pdf() -> bytes:
    # Starts like a PDF, so only the size check can reject it.
    return b"%PDF-1.4\n" + b"0" * (6 * 1024 * 1024)


def no_text_layer_pdf() -> bytes:
    # A page with nothing on it extracts no text, like a scanned image does.
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def truncated_pdf() -> bytes:
    data = (SAMPLES / "AmazonWebServices.pdf").read_bytes()
    return data[: len(data) // 2]
