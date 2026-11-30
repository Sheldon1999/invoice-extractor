from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from .. import service, models
from ..auth import require_api_key
from ..config import settings
from ..database import get_db
from ..llm_errors import upstream_errors
from ..extraction import CorruptPdf, NoTextLayer, NotAPdf, TooLarge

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

    try:
        with upstream_errors():
            row = service.process_upload(db, api_key, file.filename, data)
    except service.ServiceBusy as e:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(e),
            headers={"Retry-After": "10"},
        )
    except service.FileTooLarge as e:
        raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail=str(e))
    except NotAPdf as e:
        raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail=str(e))
    except (TooLarge, NoTextLayer, CorruptPdf, service.UnsupportedDocument) as e:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(e))

    return {"id": row.id, "status": row.status, "result": row.result}

@router.get("/{id}")
def get_extraction(
    id: int,
    db: Session = Depends(get_db),
    api_key: models.ApiKey = Depends(require_api_key)
):
    try:
         row = service.get_extraction(db, api_key, id)
    except service.ExtractionNotFound as e:
         raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))

    return {"id": row.id, "status": row.status, "result": row.result}

    