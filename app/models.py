from sqlalchemy import Column, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql.expression import text
from sqlalchemy.sql.sqltypes import TIMESTAMP
from sqlalchemy.orm import relationship
from .database import Base

class ApiKey(Base):
    __tablename__ = "api_keys"

    id = Column(Integer, primary_key=True, nullable=False)
    name = Column(String, nullable=False)
    key_hash = Column(String, nullable=False, unique=True)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, server_default=text('now()'))

class Extraction(Base):
    __tablename__ = "extractions"
    __table_args__ = (
        UniqueConstraint("api_key_id", "content_sha256", name="uq_extractions_api_key_content_hash"),
    )

    id = Column(Integer, primary_key=True, nullable=False)
    api_key_id = Column(Integer, ForeignKey("api_keys.id", ondelete="CASCADE"), nullable=False)
    filename = Column(String, nullable=False)
    status = Column(String, nullable=False)
    result = Column(JSONB, nullable=True)
    model = Column(String, nullable=False)
    # NULL for rows created before deduplication existed: their PDF bytes were never stored.
    content_sha256 = Column(String(64), nullable=True)
    created_at = Column(TIMESTAMP(timezone=True), nullable=False, server_default=text('now()'))
    api_key = relationship("ApiKey")