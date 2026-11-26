import logging
from contextlib import contextmanager

import openai
from fastapi import HTTPException, status
from instructor.core.exceptions import InstructorRetryException

logger = logging.getLogger(__name__)

def _to_http(e: openai.OpenAIError) -> HTTPException:
    # Order matters:
        # RateLimitError is an APIStatusError,
        # APITimeOutError is an APICOnnectionError
    if isinstance(e, openai.APIConnectionError):
        logger.warning("LLM provider unreachable: %s", e)
        return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="LLM provider unavailable")
    if isinstance(e, openai.RateLimitError):
        logger.warning("LLM provider rate limit: %s", e)
        retry_after = e.response.headers.get("retry-after")
        return HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="LLM rate limit reached, retry later", headers={"Retry-After": retry_after} if retry_after else None)
    logger.warning("LLM provider error: %s", e)
    return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="LLM provider error")

@contextmanager
def upstream_errors():
    """Translate LLM provider failures into HTTP errors without leaking provider
    details.

    Instructor wraps provider errors in InstructorRetryException (original in
    __cause__),
    so a provider outage must be unwrapped to avoid reporting it as bad model output.
    """
    try:
        yield
    except InstructorRetryException as e:
        if isinstance(e.__cause__, openai.OpenAIError):
            raise _to_http(e.__cause__) from e
        logger.warning("LLM output invalid after retries: %s", e)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="The model could not produce a valid result") from e
    except openai.OpenAIError as e:
        raise _to_http(e) from e