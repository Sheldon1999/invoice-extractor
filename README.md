# Invoice Extractor

Upload an invoice PDF, get clean, validated JSON back — issuer, invoice
number, date, currency, total, tax and line items — stored in Postgres and
retrievable by ID.

Runs fully local with an open-weight model via [Ollama](https://ollama.com):
**documents never leave your server.** Any OpenAI-compatible provider works
by changing three environment variables.

## Results

Measured with `scripts/eval_extract.py` on 11 real invoices from the
[invoice2data](https://github.com/invoice-x/invoice2data) test set (English,
French, Dutch; USD, EUR, INR), compared field by field against their expected
values. Model: `gpt-oss:20b` on Ollama, Apple M4.

| Field | Correct |
|---|---|
| total amount | 10/10 |
| date | 11/11 |
| currency | 11/11 |
| invoice number | 10/11 |
| issuer | 8/11 |
| failed documents | 0/11 |
| avg time per document | 17.7 s |

LLM output varies between runs: a previous run scored invoice number 9/11
and issuer 7/11. Failed documents count as wrong on every field, never as
skipped. Known misses: on three invoices the model picked the customer or
marketplace seller instead of the issuing company, and on one it returned a
different reference number instead of the invoice number.

### Known issues (being fixed)

Measured separately on the same 11 documents, all of which are genuine
invoices:

| Check | Result |
|---|---|
| Classified as an invoice (others are rejected with `422`) | 10/11 — a hotel invoice is consistently classified as a receipt |
| Totals check passes (`status: "ok"`) | 6/11 — invoices with tax-inclusive prices are flagged `needs_review` because tax gets counted twice |

Both are false alarms on the safe side: nothing is silently saved wrong,
but valid invoices are rejected or sent to review more often than they
should be.

## How it stays reliable

| Situation | Response |
|---|---|
| Valid invoice | `200`, `status: "ok"` |
| Line items + tax don't add up to the total | `200`, `status: "needs_review"` — flagged for a human, never silently saved as correct |
| Scanned / image-only PDF (no text layer) | `422` — rejected before the model is called, so nothing is invented |
| PDF that isn't an invoice | `422` with the detected type |
| File that isn't a PDF | `415` |
| File over the size limit (default 5 MB) or over 10 pages | `413` / `422` |
| Missing or invalid API key | `401` |
| Extraction belonging to another API key | `404` |
| Model provider down / rate limited / erroring | `503` / `429` with `Retry-After` / `502` |

Design choices behind that table:
- **Format rules retry, business rules flag.** Wrong date or currency format
  makes the model retry with the validation error. A total that doesn't add
  up does *not* trigger a retry — that would pressure the model to adjust
  numbers until they pass — it sets `needs_review` instead.
- **The model is told to use only values present in the text** and return
  `null` otherwise.
- **API keys are stored as SHA-256 hashes** and shown once at creation.

## Quick start

Requirements: Docker, Python 3.11+, [Ollama](https://ollama.com) (or an API
key for any OpenAI-compatible provider).

```bash
ollama pull gpt-oss:20b

python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env

docker compose up -d
alembic upgrade head
python scripts/create_api_key.py my-app     # prints the key once
uvicorn app.main:app
```

Interactive API docs: http://localhost:8000/docs

## API

All endpoints except `/health` require the `X-API-Key` header.

**Extract an invoice**

```bash
curl -s -H "X-API-Key: $API_KEY" -F file=@samples/invoices/AmazonWebServices.pdf \
  http://localhost:8000/extract/
```

```json
{
  "id": 1,
  "status": "ok",
  "result": {
    "document_type": "invoice",
    "issuer": "Amazon Web Services, Inc.",
    "invoice_number": "42183017",
    "date": "2014-08-03",
    "currency": "USD",
    "total": "4.11",
    "tax": "0",
    "line_items": [
      { "description": "AWS Data Transfer", "amount": "0.01" },
      { "description": "Amazon Elastic Compute Cloud", "amount": "1.87" },
      { "description": "Amazon Glacier", "amount": "2.22" },
      { "description": "Amazon Simple Storage Service", "amount": "0.01" }
    ]
  }
}
```

Amounts are returned as decimal strings to avoid floating-point rounding.

**Fetch a stored extraction**

```bash
curl -s -H "X-API-Key: $API_KEY" http://localhost:8000/extract/1
```

## Configuration

Set in `.env` (see `.env.example`):

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | Postgres connection string |
| `LLM_BASE_URL` | OpenAI-compatible endpoint (Ollama: `http://localhost:11434/v1`) |
| `LLM_API_KEY` | Provider API key (any value for Ollama) |
| `LLM_MODEL` | Model name, e.g. `gpt-oss:20b` |
| `LLM_TIMEOUT` | Seconds per model call (default 60) |
| `MAX_UPLOAD_MB` | Upload size limit (default 5) |

## Evaluate it yourself

```bash
python scripts/eval_extract.py
```

Prints the accuracy table above; every miss is listed on stderr.

## Limits

- Text-based PDFs only; scanned documents are rejected (no OCR yet).
- Up to 10 pages per document.
- Invoices only; documents classified as receipts or anything else are
  rejected (see Known issues).

## Stack

FastAPI · Pydantic · Instructor · pypdf · SQLAlchemy 2 · Alembic · PostgreSQL ·
OpenAI-compatible LLM API (Ollama by default)

## Credits

Sample invoices and expected values in `samples/invoices/` are from
[invoice2data](https://github.com/invoice-x/invoice2data), MIT licensed — see
`samples/invoices/LICENSE-invoice2data.md`.
