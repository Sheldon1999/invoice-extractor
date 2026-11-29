import ipaddress
import socket
from urllib.parse import urlparse

import httpx2

from .config import settings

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
        raise UnsafeUrl("URL has not hostname")

    try:
        addrinfo = socket.getaddrinfo(parsed.hostname, None)
    except socket.gaierror as e:
        raise UnsafeUrl(f"could not resolve host: {parsed.hostname}") from e

    for family, _, _, _, sockaddr in addrinfo:
        ip = ipaddress.ip_address(sockaddr[0])
        if not ip.is_global:
            raise UnsafeUrl(f"host resolves to a non-public address: {ip}")

def download_pdf(url: str) -> bytes:
    _assert_public_https(url)

    limit = settings.max_upload_mb * 1024 * 1024
    chunks = bytearray()

    try:
        with httpx2.stream("GET", url, follow_redirects=False, timeout=10) as response:
            if 300 <= response.status_code < 400:
                raise DownloadFailed(f"server returned a redirect ({response.status_code})")

            if response.status_code != 200:
                raise DownloadFailed(f"download failed with status {response.status_code}")

            for chunk in response.iter_bytes():
                chunks.extend(chunk)
                if len(chunks) > limit:
                    raise FileTooLarge(f"download exceeds {settings.max_upload_mb}MB limit")
    except httpx2.HTTPError as e:
        raise DownloadFailed(f"download failed: {e}") from e

    return bytes(chunks)