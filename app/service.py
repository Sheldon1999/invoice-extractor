import datetime
import hashlib
import threading

from sqlalchemy import func, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import extraction, models
from .config import settings

class ServiceError(Exception):
    """Base for service-layer domain exceptions."""

class FileTooLarge(ServiceError):
    pass

class UnsupportedDocument(ServiceError):
    pass

class ExtractionNotFound(ServiceError):
    pass

class ServiceBusy(ServiceError):
    pass

_extraction_slots = threading.BoundedSemaphore(settings.max_concurrent_extractions)

def _extract_invoice_limited(text: str):
    if not _extraction_slots.acquire(timeout=5):
        raise ServiceBusy("too many extractions in flight, try again shortly")
    try:
        return extraction.extract_invoice(text)
    finally:
        _extraction_slots.release()

# A "processing" claim older than this is assumed dead (the process crashed
# mid-extraction) and may be taken over; otherwise that PDF would be stuck forever.
STALE_CLAIM_AFTER = datetime.timedelta(seconds=settings.llm_timeout * 3)

def _claim(db: Session, api_key: models.ApiKey, filename: str, content_hash: str) -> tuple[models.Extraction, bool]:
    """Return (row, owned). The unique constraint guarantees one owner per (key, content)."""
    row = models.Extraction(
        api_key_id=api_key.id,
        filename=filename,
        status="processing",
        result=None,
        model=settings.llm_model,
        content_sha256=content_hash,
    )
    db.add(row)
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        conflict = e
    else:
        db.refresh(row)
        return row, True

    existing = (
        db.query(models.Extraction)
        .filter(
            models.Extraction.api_key_id == api_key.id,
            models.Extraction.content_sha256 == content_hash,
        )
        .first()
    )
    if existing is None:
        raise conflict  # not the duplicate constraint (e.g. the API key was deleted)

    if existing.status == "processing":
        # Atomic takeover: only one caller can move a stale claim's timestamp.
        taken = db.execute(
            update(models.Extraction)
            .where(
                models.Extraction.id == existing.id,
                models.Extraction.status == "processing",
                models.Extraction.created_at < func.now() - STALE_CLAIM_AFTER,
            )
            .values(created_at=func.now())
        )
        db.commit()
        if taken.rowcount == 1:
            db.refresh(existing)
            return existing, True

    return existing, False

def process_upload(db: Session, api_key: models.ApiKey, filename: str, data: bytes) -> models.Extraction:
    limit = settings.max_upload_mb * 1024 * 1024

    if len(data) > limit:
        raise FileTooLarge(f"file exceeds {settings.max_upload_mb}MB limit")

    # Cheap checks first: a file that can't be parsed never touches the database.
    text = extraction.pdf_to_text(data)

    row, owned = _claim(db, api_key, filename, hashlib.sha256(data).hexdigest())
    if not owned:
        return row  # finished earlier, or still processing elsewhere

    try:
        invoice = _extract_invoice_limited(text)

        if invoice.document_type not in extraction.ACCEPTED_TYPES:
            raise UnsupportedDocument(f"document is not an invoice or receipt (detected: {invoice.document_type})")

        row.status = "ok" if extraction.totals_match(invoice) else "needs_review"
        row.result = invoice.model_dump(mode="json")
        db.commit()
    except Exception:
        db.rollback()
        db.delete(row)
        db.commit()
        raise

    db.refresh(row)
    return row

def get_extraction(
    db: Session,
    api_key: models.ApiKey,
    extraction_id: int
) -> models.Extraction:
    row = (
         db.query(models.Extraction)
         .filter(models.Extraction.id == extraction_id, models.Extraction.api_key_id == api_key.id)
         .first()
    )

    if not row:
         raise ExtractionNotFound(f"extraction with id: {extraction_id} not found")

    return row

def list_extractions(
    db: Session,
    api_key: models.ApiKey,
    limit: int
) -> list[models.Extraction]:
    return (
         db.query(models.Extraction)
         .filter(models.Extraction.api_key_id == api_key.id)
         .order_by(models.Extraction.created_at.desc())
         .limit(limit)
         .all()
    )

