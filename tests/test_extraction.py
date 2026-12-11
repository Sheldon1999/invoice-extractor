from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app import extraction

from . import pdf_fixtures

SAMPLES = Path(__file__).resolve().parent.parent / "samples" / "invoices"


def test_pdf_to_text_gives_text_for_a_real_pdf():
    data = (SAMPLES / "AmazonWebServices.pdf").read_bytes()
    text = extraction.pdf_to_text(data)
    assert "Amazon" in text


def test_pdf_to_text_scanned_pdf_has_no_text_layer():
    with pytest.raises(extraction.NoTextLayer):
        extraction.pdf_to_text(pdf_fixtures.no_text_layer_pdf())


def test_pdf_to_text_truncated_pdf_is_corrupt():
    with pytest.raises(extraction.CorruptPdf):
        extraction.pdf_to_text(pdf_fixtures.truncated_pdf())


def test_pdf_to_text_non_pdf_is_rejected():
    with pytest.raises(extraction.NotAPdf):
        extraction.pdf_to_text(pdf_fixtures.not_a_pdf())


def _invoice(total, tax, line_amounts) -> extraction.Invoice:
    return extraction.Invoice(
        document_type="invoice",
        issuer="Acme",
        invoice_number="1",
        date=date(2024, 1, 1),
        currency="USD",
        total=Decimal(str(total)),
        tax=Decimal(str(tax)) if tax is not None else None,
        line_items=[extraction.LineItem(description="x", amount=Decimal(str(a))) for a in line_amounts],
    )


def test_totals_match_tax_added_on_top():
    # items 100 + tax 10 = total 110
    inv = _invoice(total=110, tax=10, line_amounts=[100])
    assert extraction.totals_match(inv) is True


def test_totals_match_tax_listed_as_its_own_line():
    # tax itself is one of the line items: 100 + 10 = 110 = total
    inv = _invoice(total=110, tax=None, line_amounts=[100, 10])
    assert extraction.totals_match(inv) is True


def test_totals_match_tax_already_inside_prices():
    # line amounts already sum to total; tax is informational only
    inv = _invoice(total=110, tax=10, line_amounts=[110])
    assert extraction.totals_match(inv) is True


def test_totals_match_bad_invoice_is_false():
    inv = _invoice(total=999, tax=10, line_amounts=[100])
    assert extraction.totals_match(inv) is False