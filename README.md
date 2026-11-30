# Invoice Extractor

![CI](https://github.com/Sheldon1999/invoice-extractor/actions/workflows/ci.yml/badge.svg)

Upload an invoice PDF, get clean, validated JSON back — issuer, invoice
number, date, currency, total, tax and line items — stored in Postgres and
retrievable by ID.

Runs fully local with an open-weight model via [Ollama](https://ollama.com):
**documents never leave your server.** Any OpenAI-compatible provider works
by changing three environment variables.

## Results

Measured with `scripts/eval_extract.py` on 11 real invoices from the
[invoice2data](https://github.com/invoice-x/invoice2data) test set (English,
French, Dutch; USD, EUR, INR), compared against their expected values. All 11
are genuine, correct invoices, so the API should accept every one with
`status: "ok"`. Model: `gpt-oss:20b` on Ollama, Apple M4. Two runs of the
current version:

| Check | Run 1 | Run 2 |
|---|---|---|
| accepted by the API | 11/11 | 11/11 |
| `status: "ok"` (not sent to review) | 10/11 | 10/11 |
| total amount | 10/10 | 10/10 |
| date | 11/11 | 11/11 |
| currency | 11/11 | 11/11 |
| invoice number | 9/11 | 9/11 |
| issuer | 7/11 | 7/11 |
| failed documents | 0/11 | 0/11 |
| avg time per document | 23.1 s | 22.1 s |

Failed documents count as wrong on every field, never as skipped. Results
vary between runs by about one document per field, so differences that
small aren't meaningful on 11 documents.

Known misses: on some invoices the model returns the customer or the
marketplace seller as the issuer, or a customer/reference number as the
invoice number. One invoice is sent to review because its totals don't
reconcile — a false alarm on the safe side.

Earlier version, for comparison: accepted 10/11 (a hotel invoice was
classified as a receipt and rejected) and `status: "ok"` 6/11 (tax counted
twice on tax-inclusive invoices). Both fixed; see the commit history.

## How it stays reliable

| Situation | Response |
|---|---|
| Valid invoice | `200`, `status: "ok"` |
| Line items + tax don't add up to the total | `200`, `status: "needs_review"` — flagged for a human, never silently saved as correct |
| Scanned / image-only PDF (no text layer) | `422` — rejected before the model is called, so nothing is invented |
| Document that is neither an invoice nor a receipt | `422` with the detected type |
| Damaged PDF | `422` |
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

## Use it from AI apps (MCP)

The same extraction service is available as an
[MCP](https://modelcontextprotocol.io) server, so assistants such as Claude
Desktop, Claude Code or your own agents can extract invoices directly. Both
modes use the same database and API keys as the REST API.

| Tool | Local (stdio) | Remote (HTTP) | Writes data |
|---|---|---|---|
| `extract_invoice(filename)` — a PDF from the configured folder | ✅ | — | yes |
| `extract_invoice_from_url(url)` — a PDF at a public `https://` URL | — | ✅ | yes |
| `get_extraction(extraction_id)` | ✅ | ✅ | no |
| `list_extractions(limit)` | ✅ | ✅ | no |

**Local mode** runs on your machine and reads PDFs from one folder only
(`MCP_FILES_DIR`); paths outside it, including `..` and symlinks, are
refused. It acts as the API key in `MCP_API_KEY`. Claude Desktop
(`~/Library/Application Support/Claude/claude_desktop_config.json` on macOS):

```json
{
  "mcpServers": {
    "invoice-extractor": {
      "command": "/path/to/invoice-extractor/.venv/bin/python",
      "args": ["-m", "app.mcp_server"],
      "cwd": "/path/to/invoice-extractor",
      "env": { "PYTHONPATH": "/path/to/invoice-extractor" }
    }
  }
}
```

**Remote mode** is served by the API itself at `/mcp` (Streamable HTTP).
Each request authenticates with an API key as a bearer token, and every
client only sees its own extractions. Claude Code:

```bash
claude mcp add --transport http invoices http://localhost:8000/mcp \
  --header "Authorization: Bearer $API_KEY"
```

URL extraction only fetches public `https://` addresses: private, loopback
and cloud-metadata addresses are refused, redirects are not followed, and
downloads stop at the size limit or after 30 seconds.

Extraction itself runs on your configured model (local by default), but
results returned to an assistant become part of that assistant's
conversation.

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
| `MCP_API_KEY` | API key the local MCP server acts as |
| `MCP_FILES_DIR` | The only folder the local MCP server may read PDFs from |

## Evaluate it yourself

```bash
python scripts/eval_extract.py
```

Prints the accuracy table above; every miss is listed on stderr.

## Limits

- Text-based PDFs only; scanned documents are rejected (no OCR yet).
- Up to 10 pages per document.
- Invoices and receipts; other documents are detected and rejected. The
  detected type is returned as `document_type`.

## Engineering

![CI](https://github.com/Sheldon1999/invoice-extractor/actions/workflows/ci.yml/badge.svg)
— 29 tests (`pytest`), none of them calling the model or the network: PDF parsing,
rejections, the totals check, auth and ownership, the SSRF guard, the download deadline
and MCP path safety, against real code and a real Postgres.

**Idempotency:** uploading the same bytes twice for the same API key returns the original
row instead of paying for a second model call. A unique constraint on
`(api_key_id, content_sha256)` decides which request does the work, so it holds under real
concurrency: 5 identical uploads sent at the same moment produced **1 row and 1 model
call**; the 4 duplicates answered in 0.04 s with `status: "processing"` and the same id
(poll `GET /extract/{id}` for the result). If a server dies mid-extraction, its claim is
taken over after 3 × `LLM_TIMEOUT` instead of blocking that document forever.

**Concurrency limit:** `MAX_CONCURRENT_EXTRACTIONS` (default 2) caps how many model calls
run at once. In these runs Ollama handled one generation at a time: without a limit, 11
requests queued behind the model and the last finished after 172.6 s — almost 3× the
default `LLM_TIMEOUT` of 60 s (this run used 180 s, so none timed out). With the limit,
requests beyond it fail fast with `503` and `Retry-After: 10`.

**Load tests** (Apple M4, `gpt-oss:20b` via Ollama, 11 real invoices, `oha`):

| | Without a limit (100) | With the limit (2) |
|---|---|---|
| Extractions: `200` / `503` | 11 / 0 | 2 / 9 |
| Slowest successful extraction | 172.6 s | 50.0 s |
| `/health` p99 during the load | 0.144 ms | 0.19 ms¹ |

¹ captured during a lighter retry of this run, not the exact 2/9 split above — `/health`
stayed sub-millisecond in every run measured, confirming the async route never waits on the
worker threads or the semaphore.

Auth + DB-only throughput, no model involved (`GET /extract/<missing-id>`, c=50):

| req/s | p99 | errors |
|---|---|---|
| 1183.6 | 128 ms | 0 |

## Stack

FastAPI · Pydantic · Instructor · pypdf · SQLAlchemy 2 · Alembic · PostgreSQL ·
FastMCP · OpenAI-compatible LLM API (Ollama by default)

## Credits

Sample invoices and expected values in `samples/invoices/` are from
[invoice2data](https://github.com/invoice-x/invoice2data), MIT licensed — see
`samples/invoices/LICENSE-invoice2data.md`.
