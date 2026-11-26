import io
import re
import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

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
    amount: Decimal = Field(description="The line's amount exactly as printed on the document")

class Invoice(BaseModel):
    document_type: Literal["invoice", "receipt", "other"] = Field(
        description="invoice: any bill or invoice, including tax invoices and hotel/booking invoices; "
        "receipt: proof of payment for a purchase; other: anything that is neither"
    )
    issuer: str = Field(
        description="The company that issued the document and is owed or received the money (the seller). "
        "Not the customer, bill-to or ship-to party."
    )
    invoice_number: str | None
    date: datetime.date = Field(description="The invoice date")
    currency: str = Field(description="ISO 4217 code, e.g. USD, EUR, INR")
    total: Decimal = Field(description="The final amount due or paid, including tax")
    tax: Decimal | None = Field(description="Total tax amount, if stated separately")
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

# Rejecting a valid document costs the client; only clearly unrelated documents are rejected.
ACCEPTED_TYPES = {"invoice", "receipt"}

def totals_match(inv: Invoice) -> bool:
    if not inv.line_items:
        return True

    items_total = sum((item.amount for item in inv.line_items), Decimal("0"))
    tax = inv.tax or Decimal("0")

    # Line amounts are printed either before tax (items + tax = total) or
    # tax-inclusive / with tax as its own line (items = total). Accept both.
    return any(abs(candidate - inv.total) <= Decimal("0.01") for candidate in (items_total, items_total + tax))