import ipaddress
import logging
import socket
import time
from urllib.parse import urlparse

import httpx2

from .config import settings

logger = logging.getLogger(__name__)

# Per-read timeout alone lets a server drip one byte every few seconds forever.
READ_TIMEOUT_S = 10
TOTAL_DEADLINE_S = 30

class FetchError(Exception):
    """Base for PDF-download domain exceptions."""

class UnsafeUrl(FetchError):
    pass

class DownloadFailed(FetchError):
    pass

class FileTooLarge(FetchError):
    pass

def _assert_public_https(url: str) -> None:
    parsed = urlparse(url=url)

    if parsed.scheme != "https":
        raise UnsafeUrl("only https:// URLs are allowed")

    if not parsed.hostname:
        raise UnsafeUrl("URL has no hostname")

    try:
        addrinfo = socket.getaddrinfo(parsed.hostname, None)
    except socket.gaierror as e:
        raise UnsafeUrl(f"could not resolve host: {parsed.hostname}") from e

    for family, _, _, _, sockaddr in addrinfo:
        ip = ipaddress.ip_address(sockaddr[0])
        if not ip.is_global:
            # Log the address, but don't tell the caller what internal hosts resolve to.
            logger.warning("blocked non-public address %s for host %s", ip, parsed.hostname)
            raise UnsafeUrl("URL is not allowed: it points to a private or local address")

def download_pdf(url: str) -> bytes:
    _assert_public_https(url)

    limit = settings.max_upload_mb * 1024 * 1024
    deadline = time.monotonic() + TOTAL_DEADLINE_S
    chunks = bytearray()

    try:
        with httpx2.stream("GET", url, follow_redirects=False, timeout=READ_TIMEOUT_S) as response:
            if 300 <= response.status_code < 400:
                raise DownloadFailed(f"server returned a redirect ({response.status_code})")

            if response.status_code != 200:
                raise DownloadFailed(f"download failed with status {response.status_code}")

            for chunk in response.iter_bytes():
                chunks.extend(chunk)
                if len(chunks) > limit:
                    raise FileTooLarge(f"download exceeds {settings.max_upload_mb}MB limit")
                if time.monotonic() > deadline:
                    raise DownloadFailed(f"download took longer than {TOTAL_DEADLINE_S}s")
    except httpx2.TimeoutException as e:
        raise DownloadFailed("download timed out") from e
    except httpx2.HTTPError as e:
        # Library error text can contain internal details; log it, return a generic message.
        logger.warning("download of %s failed: %s", url, e)
        raise DownloadFailed("download failed") from e

    return bytes(chunks)