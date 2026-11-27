import hashlib
from pathlib import Path
from typing import Annotated

import openai
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from instructor.core.exceptions import InstructorRetryException
from mcp.types import ToolAnnotations
from pydantic import Field

from . import extraction, models, service
from .config import settings
from .database import SessionLocal

mcp = FastMCP("Invoice Extractor", mask_error_details=True)

if not settings.mcp_api_key:
    raise SystemExit("MCP_API_KEY is not set")

if not settings.mcp_files_dir:
    raise SystemExit("MCP_FILES_DIR is not set")

_key_hash = hashlib.sha256(settings.mcp_api_key.encode()).hexdigest()

with SessionLocal() as _db:
    _api_key_row = _db.query(models.ApiKey).filter(models.ApiKey.key_hash == _key_hash).first()

if _api_key_row is None:
    raise SystemExit("MCP_API_KEY does not match any known API key")

API_KEY_ID = _api_key_row.id
FILES_DIR = Path(settings.mcp_files_dir).resolve()

DOMAIN_ERRORS = (
    extraction.NotAPdf,
    extraction.CorruptPdf,
    extraction.NoTextLayer,
    extraction.TooLarge,
    service.FileTooLarge,
    service.UnsupportedDocument,
)

@mcp.tool(annotations=ToolAnnotations(read_only_hint=False))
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

    try:
        size = path.stat().st_size
    except FileNotFoundError:
        raise ToolError(f"file not found: {filename}")

    if size > settings.max_upload_mb * 1024 * 1024:
        raise ToolError(f"file exceeds {settings.max_upload_mb}MB limit")

    data = path.read_bytes()

    with SessionLocal() as db:
        api_key = db.query(models.ApiKey).filter(models.ApiKey.id == API_KEY_ID).first()
        try:
            row = service.process_upload(db, api_key, filename, data)
        except DOMAIN_ERRORS as e:
            raise ToolError(str(e))
        except (openai.OpenAIError, InstructorRetryException):
            raise ToolError("model provier unavailable, try again")

    return {"id": row.id, "status": row.status, "result": row.result}

@mcp.tool(annotations=ToolAnnotations(read_only_hint=True))
def get_extraction(extraction_id: int) -> dict:
    """Fetch a previously run invoice/receipt extraction by its id.

    Returns the extraction's id, status (ok/needs_review), and
    extracted result.
    """
    with SessionLocal() as db:
        api_key = db.query(models.ApiKey).filter(models.ApiKey.id == API_KEY_ID).first()
        try:
            row = service.get_extraction(db, api_key, extraction_id)
        except service.ExtractionNotFound as e:
            raise ToolError(str(e))

        return {"id": row.id, "status": row.status, "result": row.result}

@mcp.tool(annotations=ToolAnnotations(read_only_hint=True))
def list_extractions(limit: Annotated[int, Field(ge=1, le=50)] = 10) -> list[dict]:
    """List the most recent invoice/receipt extractions, newest first.

    limit: how many to return, between 1 and 50 (default 10).
    """
    with SessionLocal() as db:
        api_key = db.query(models.ApiKey).filter(models.ApiKey.id ==
API_KEY_ID).first()
        rows = service.list_extractions(db, api_key, limit)

    return [{"id": row.id, "status": row.status, "result": row.result}
for row in rows]

if __name__ == "__main__":
    mcp.run()