from pathlib import Path

BREAK = Path(__file__).resolve().parent.parent / "break"


def test_no_key_is_401(client):
    r = client.post("/extract/", files={"file": ("x.pdf", b"%PDF-1.4 x")})
    assert r.status_code == 401


def test_wrong_key_is_401(client):
    r = client.post(
        "/extract/",
        headers={"X-API-Key": "ie_not-a-real-key"},
        files={"file": ("x.pdf", b"%PDF-1.4 x")},
    )
    assert r.status_code == 401


def test_non_pdf_file_is_415(client, api_key_a):
    data = (BREAK / "fake.pdf").read_bytes()
    r = client.post(
        "/extract/",
        headers={"X-API-Key": api_key_a},
        files={"file": ("fake.pdf", data)},
    )
    assert r.status_code == 415


def test_oversized_file_is_413(client, api_key_a):
    data = (BREAK / "big.pdf").read_bytes()
    assert len(data) > 5 * 1024 * 1024
    r = client.post(
        "/extract/",
        headers={"X-API-Key": api_key_a},
        files={"file": ("big.pdf", data)},
    )
    assert r.status_code == 413


def test_scanned_pdf_is_422(client, api_key_a):
    data = (BREAK / "scanned.pdf").read_bytes()
    r = client.post(
        "/extract/",
        headers={"X-API-Key": api_key_a},
        files={"file": ("scanned.pdf", data)},
    )
    assert r.status_code == 422


def test_damaged_pdf_is_422(client, api_key_a):
    data = (BREAK / "notes.pdf").read_bytes()
    truncated = data[: len(data) // 2]
    r = client.post(
        "/extract/",
        headers={"X-API-Key": api_key_a},
        files={"file": ("notes.pdf", truncated)},
    )
    assert r.status_code == 422