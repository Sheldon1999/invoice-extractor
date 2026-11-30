import hashlib
from pathlib import Path
from urllib.parse import urlparse
from typing import Annotated

import openai
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from .mcp_auth import ApiKeyVerifier
from fastmcp.server.dependencies import get_access_token
from instructor.core.exceptions import InstructorRetryException
from mcp.types import ToolAnnotations
from pydantic import Field

from . import extraction, models, service, fetch
from .config import settings
from .database import SessionLocal

local_mcp = FastMCP("Invoice Extractor (local)", mask_error_details=True)
remote_mcp = FastMCP("Invoice Extractor", mask_error_details=True, auth = ApiKeyVerifier())

LOCAL_API_KEY_ID: int | None = None

FILES_DIR: Path | None = None

DOMAIN_ERRORS = (
    extraction.NotAPdf,
    extraction.CorruptPdf,
    extraction.NoTextLayer,
    extraction.TooLarge,
    service.FileTooLarge,
    service.UnsupportedDocument,
)

def _current_api_key(db) -> models.ApiKey:
    token = get_access_token()
    key_id = int(token.client_id) if token else LOCAL_API_KEY_ID

    api_key = db.query(models.ApiKey).filter(models.ApiKey.id == key_id).first()
    if api_key is None:
        raise ToolError("API key revoked")
    return api_key

def _save_upload(db, api_key, filename, data) -> models.Extraction:
    try:
        return service.process_upload(db, api_key, filename, data)
    except service.ServiceBusy:
        raise ToolError("server busy, retry in a few seconds")
    except DOMAIN_ERRORS as e:
        raise ToolError(str(e))
    except InstructorRetryException as e:
        if isinstance(e.__cause__, openai.OpenAIError):
            raise ToolError("model provider unavailable, try again")
        raise ToolError("the model could not produce a valid result")
    except openai.OpenAIError:
        raise ToolError("model provider unavailable, try again")


def extract_invoice(filename: str) -> dict:
    """Extract structured invoice/receipt data from a PDF in the
    server's allowed inbox folder.

    filename: name of a .pdf file inside the configured files
    directory (no subpaths, no ..).
    Runs OCR/text extraction and an LLM call, then saves and returns
    the result.
    """
    path = (FILES_DIR / filename).resolve()

    if not path.is_relative_to(FILES_DIR):
        raise ToolError("file must be inside the allowed folder")

    if path.suffix.lower() != ".pdf":
        raise ToolError("only .pdf files are allowed")

    if not path.is_file():
        raise ToolError(f"file not found: {filename}")

    if path.stat().st_size > settings.max_upload_mb * 1024 * 1024:
        raise ToolError(f"file exceeds {settings.max_upload_mb}MB limit")

    data = path.read_bytes()

    with SessionLocal() as db:
        row = _save_upload(db, _current_api_key(db), filename, data)

    return {"id": row.id, "status": row.status, "result": row.result}


def get_extraction(extraction_id: int) -> dict:
    """Fetch a previously run invoice/receipt extraction by its id.

    Returns the extraction's id, status (ok/needs_review), and
    extracted result.
    """
    with SessionLocal() as db:
        api_key = _current_api_key(db)
        try:
            row = service.get_extraction(db, api_key, extraction_id)
        except service.ExtractionNotFound as e:
            raise ToolError(str(e))

        return {"id": row.id, "status": row.status, "result": row.result}

def extract_invoice_from_url(url: str) -> dict:
    """Download a PDF invoice/receipt from a public https URL and extract it."""
    try:
        data = fetch.download_pdf(url)
    except (fetch.UnsafeUrl, fetch.DownloadFailed, fetch.FileTooLarge) as e:
        raise ToolError(str(e))

    filename = Path(urlparse(url).path).name or "download.pdf"

    with SessionLocal() as db:
        row = _save_upload(db, _current_api_key(db), filename, data)

    return {"id": row.id, "status": row.status, "result": row.result}

def list_extractions(limit: Annotated[int, Field(ge=1, le=50)] = 10) -> list[dict]:
    """List the most recent invoice/receipt extractions, newest first.

    limit: how many to return, between 1 and 50 (default 10).
    """
    with SessionLocal() as db:
        rows = service.list_extractions(db, _current_api_key(db), limit)

    return [{"id": row.id, "status": row.status, "result": row.result}
for row in rows]

for server in (local_mcp, remote_mcp):
    server.tool(get_extraction, annotations=ToolAnnotations(read_only_hint=True))
    server.tool(list_extractions, annotations=ToolAnnotations(read_only_hint=True))

local_mcp.tool(extract_invoice, annotations=ToolAnnotations(read_only_hint=False))
remote_mcp.tool(extract_invoice_from_url, annotations=ToolAnnotations(read_only_hint=False))

if __name__ == "__main__":
    if not settings.mcp_api_key:
        raise SystemExit("MCP_API_KEY not set")

    if not settings.mcp_files_dir:
            raise SystemExit("MCP_FILES_DIR not set")

    _key_hash = hashlib.sha256(settings.mcp_api_key.encode()).hexdigest()

    with SessionLocal() as _db:
        _api_key_row = _db.query(models.ApiKey).filter(models.ApiKey.key_hash == _key_hash).first()

    if _api_key_row is None:
        raise SystemExit("MCP_API_KEY does not match any known API key")

    LOCAL_API_KEY_ID = _api_key_row.id
    FILES_DIR = Path(settings.mcp_files_dir).resolve()

    local_mcp.run()