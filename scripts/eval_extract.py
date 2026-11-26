import json
import re
import sys
import time
from decimal import Decimal
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))

from app import extraction

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "samples" / "invoices"


def normalize_invoice_number(s: str) -> str:
    return re.sub(r"[#\s]", "", s).upper()


def check_amount(expected, invoice) -> bool:
    return abs(Decimal(str(expected)) - invoice.total) <= Decimal("0.01")


def check_date(expected, invoice) -> bool:
    return expected == invoice.date.isoformat()


def check_currency(expected, invoice) -> bool:
    return expected == invoice.currency


def check_invoice_number(expected, invoice) -> bool:
    if invoice.invoice_number is None:
        return False
    return normalize_invoice_number(expected) == normalize_invoice_number(invoice.invoice_number)


def check_issuer(expected, invoice) -> bool:
    a, b = expected.lower(), invoice.issuer.lower()
    return a in b or b in a


FIELDS = {
    "amount": check_amount,
    "date": check_date,
    "currency": check_currency,
    "invoice_number": check_invoice_number,
    "issuer": check_issuer,
}


def main():
    pdfs = sorted(SAMPLES_DIR.glob("*.pdf"))

    correct = {field: 0 for field in FIELDS}
    applicable = {field: 0 for field in FIELDS}
    durations = []
    failures = []
    misses = []
    # Every sample is a genuine, correct invoice: the API should accept it and
    # return status "ok". Score that decision, not only the fields.
    accepted = 0
    status_ok = 0

    for pdf_path in pdfs:
        expected = json.loads(pdf_path.with_suffix(".json").read_text())[0]

        start = time.monotonic()
        try:
            text = extraction.pdf_to_text(pdf_path.read_bytes())
            invoice = extraction.extract_invoice(text)
        except Exception as e:
            # A failed document counts as wrong on every field, never as skipped:
            # skipping would inflate the scores.
            failures.append(f"{pdf_path.name}: {type(e).__name__}")
            invoice = None
        else:
            durations.append(time.monotonic() - start)
            if invoice.document_type in extraction.ACCEPTED_TYPES:
                accepted += 1
            else:
                misses.append(f"{pdf_path.name} rejected as {invoice.document_type!r}")
            if extraction.totals_match(invoice):
                status_ok += 1
            else:
                misses.append(f"{pdf_path.name} flagged needs_review")

        for field, check in FIELDS.items():
            expected_value = expected.get(field)
            if expected_value is None:
                continue
            applicable[field] += 1
            if invoice is not None and check(expected_value, invoice):
                correct[field] += 1
            elif invoice is not None:
                got = invoice.total if field == "amount" else getattr(invoice, field)
                misses.append(f"{pdf_path.name} {field}: expected {expected_value!r}, got {got!r}")

    print(f"| Field | Score |")
    print(f"|---|---|")
    for field in FIELDS:
        print(f"| {field} | {correct[field]}/{applicable[field]} |")
    if durations:
        print(f"| avg seconds/doc | {sum(durations) / len(durations):.1f}s |")
    print(f"| failed documents | {len(failures)}/{len(pdfs)} |")
    print(f"| accepted by the API | {accepted}/{len(pdfs)} |")
    print(f"| status ok (not needs_review) | {status_ok}/{len(pdfs)} |")

    for line in failures:
        print(f"FAILED {line}", file=sys.stderr)
    for line in misses:
        print(f"MISS {line}", file=sys.stderr)


if __name__ == "__main__":
    main()