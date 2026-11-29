import socket
import threading
import time

import pytest

from app import fetch

SSRF_URLS = [
    "http://example.com/x.pdf",       # wrong scheme
    "file:///etc/passwd",             # wrong scheme
    "https://127.0.0.1/x.pdf",        # loopback
    "https://[::1]/x.pdf",            # loopback, IPv6
    "https://169.254.169.254/x.pdf",  # link-local / cloud metadata
    "https://10.0.0.1/x.pdf",         # private
    "https://2130706433/x.pdf",       # decimal-encoded 127.0.0.1
]


@pytest.mark.parametrize("url", SSRF_URLS)
def test_download_pdf_rejects_unsafe_url(url):
    with pytest.raises(fetch.UnsafeUrl):
        fetch.download_pdf(url)


class _SlowServer:
    def __init__(self):
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen(1)
        self.port = self._sock.getsockname()[1]
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self):
        self._sock.settimeout(5)
        try:
            conn, _ = self._sock.accept()
        except OSError:
            return
        try:
            conn.recv(4096)
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/pdf\r\nConnection: close\r\n\r\n")
            while not self._stop.is_set():
                conn.sendall(b"%PDF-1.4 ")
                time.sleep(0.3)
        except OSError:
            pass
        finally:
            conn.close()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/slow.pdf"

    def stop(self):
        self._stop.set()
        self._sock.close()
        self._thread.join(timeout=2)


@pytest.fixture
def slow_server():
    server = _SlowServer()
    yield server
    server.stop()


def test_download_pdf_enforces_total_deadline(monkeypatch, slow_server):
    monkeypatch.setattr(fetch, "TOTAL_DEADLINE_S", 2)
    monkeypatch.setattr(fetch, "_assert_public_https", lambda url: None)  # skip the guard: testing the deadline, not SSRF

    start = time.monotonic()
    with pytest.raises(fetch.DownloadFailed):
        fetch.download_pdf(slow_server.url)
    elapsed = time.monotonic() - start

    assert elapsed < 3