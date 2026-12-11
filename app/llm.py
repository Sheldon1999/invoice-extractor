import instructor
from langfuse.openai import OpenAI

from .config import settings

sync_client = OpenAI(base_url=settings.llm_base_url, api_key=settings.llm_api_key, timeout=settings.llm_timeout, max_retries=1)
instructor_client = instructor.from_openai(sync_client, mode=instructor.Mode.JSON)
