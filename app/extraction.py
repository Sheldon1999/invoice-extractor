import io
import re
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, field_validator

from .config import settings
from .llm import instructor_client

from pypdf import PdfReader
from pypdf.errors import PyPdfError

class PdfError(Exception):
    """Base for PDF text extraction errors"""

class NotAPdf(PdfError):
    pass

class TooLarge(PdfError):
    pass

class NoTextLayer(PdfError):
    pass

class CorruptPdf(PdfError):
    pass

MAX_PAGES = 10
MIN_TEXT_CHARS = 50

def pdf_to_text(data: bytes) -> str:
    if not data.startswith(b"%PDF"):
        raise NotAPdf("file does not start with %PDF")

    try:
        reader = PdfReader(io.BytesIO(data))

        if len(reader.pages) > MAX_PAGES:
            raise TooLarge(f"PDF has more than {MAX_PAGES} pages")

        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    except PyPdfError as e:
        raise CorruptPdf("PDF is damaged or could not be read") from e

    if len(text.strip()) < MIN_TEXT_CHARS:
        raise NoTextLayer("PDF has no extractable text layer")

    return text

class LineItem(BaseModel):
    description: str
    amount: Decimal

class Invoice(BaseModel):
    document_type: Literal["invoice", "receipt", "other"]
    issuer: str
    invoice_number: str | None
    date: date
    currency: str
    total: Decimal
    tax: Decimal | None
    line_items: list[LineItem]

    @field_validator("currency")
    @classmethod
    def currency_is_3_uppercase_letters(cls, v: str) -> str:
        if not re.fullmatch(r"[A-Z]{3}", v):
            raise ValueError("currency must be exactly 3 uppercase letters")
        return v

    @field_validator("total")
    @classmethod
    def total_is_positive(cls, v: Decimal) -> Decimal:
        if v <= 0:
            raise ValueError("total must be greater than 0")
        return v

SYSTEM_PROMPT = "Use only values present in the text; use null when absent"

def extract_invoice(text: str) -> Invoice:
    return instructor_client.chat.completions.create(
        model=settings.llm_model,
        response_model=Invoice,
        max_retries=2,
        max_tokens=1500,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": text}
        ],
        reasoning_effort="low"
    )

def totals_match(inv: Invoice) -> bool:
    if not inv.line_items:
        return True

    items_total = sum((item.amount for item in inv.line_items), Decimal("0"))
    expected = items_total + (inv.tax or Decimal("0"))

    return abs(expected - inv.total) <= Decimal("0.01")