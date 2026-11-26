import hashlib

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from . import models
from .database import get_db

def require_api_key(x_api_key: str = Header(None, alias="X-API-Key"), db: Session = Depends(get_db)) -> models.ApiKey:
    if not x_api_key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing API key")

    key_hash = hashlib.sha256(x_api_key.encode()).hexdigest()
    api_key = db.query(models.ApiKey).filter(models.ApiKey.key_hash == key_hash).first()

    if not api_key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")

    return api_key