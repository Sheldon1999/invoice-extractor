from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from .. import extraction, models
from ..auth import require_api_key
from ..config import settings
from ..database import get_db
from ..llm_errors import upstream_errors

router = APIRouter(
    prefix="/extract",
    tags=["Extract"]
)

@router.post("/")
def extract(
    file: UploadFile,
    db: Session = Depends(get_db),
    api_key: models.ApiKey = Depends(require_api_key)
):
    limit = settings.max_upload_mb * 1024 * 1024
    data = file.file.read(limit + 1)  # bounded: never load more than limit + 1 bytes

    if len(data) > limit:
        raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail=f"file exceeds {settings.max_upload_mb}MB limit")

    try:
        text = extraction.pdf_to_text(data)
    except extraction.NotAPdf:
        raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail="file is not a pdf")
    except (extraction.TooLarge, extraction.NoTextLayer, extraction.CorruptPdf) as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(e))

    with upstream_errors():
        invoice = extraction.extract_invoice(text)

    if invoice.document_type not in extraction.ACCEPTED_TYPES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"document is not an invoice or receipt (detected: {invoice.document_type})")

    result_status = "ok" if extraction.totals_match(invoice) else "needs_review"
    result = invoice.model_dump(mode="json")

    row = models.Extraction(
        api_key_id=api_key.id,
        filename=file.filename,
        status=result_status,
        result=result,
        model=settings.llm_model,
    )
    db.add(row)
    db.commit()
    db.refresh(row)

    return {"id": row.id, "status": row.status, "result": row.result}

@router.get("/{id}")
def get_extraction(
    id: int,
    db: Session = Depends(get_db),
    api_key: models.ApiKey = Depends(require_api_key)
):
    row = (
         db.query(models.Extraction)
         .filter(models.Extraction.id == id, models.Extraction.api_key_id == api_key.id)
         .first()
    )

    if not row:
         raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"extraction with id: {id} not found")

    return {"id": row.id, "status": row.status, "result": row.result}

    