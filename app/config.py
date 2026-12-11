import os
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
    # Tracing (Week 18). Optional: unset (CI, tests) = tracing off.
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_base_url: str | None = None
    model_config = SettingsConfigDict(env_file=Path(__file__).resolve().parent.parent / ".env")

settings = Settings()

# The Langfuse SDK reads only the process environment, and .env values reach
# Settings, not os.environ. Export just these three (load_dotenv would copy
# every secret into the environment). Declared rather than extra="ignore":
# undeclared keys in .env still fail fast — they crashed startup when the
# Langfuse keys were first added.
for _name in ("langfuse_public_key", "langfuse_secret_key", "langfuse_base_url"):
    if getattr(settings, _name):
        os.environ.setdefault(_name.upper(), getattr(settings, _name))