from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    database_url: str
    llm_base_url: str
    llm_api_key: str
    llm_model: str
    max_upload_mb: int = 5
    llm_timeout: int = 60
    max_concurrent_extractions: int = 2
    mcp_api_key: str | None = None
    mcp_files_dir: str | None = None
    model_config = SettingsConfigDict(env_file=Path(__file__).resolve().parent.parent / ".env")

settings = Settings()