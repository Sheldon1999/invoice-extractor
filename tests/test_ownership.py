import hashlib

from app import models


def _insert_extraction_for(db, raw_api_key: str) -> int:
    key_hash = hashlib.sha256(raw_api_key.encode()).hexdigest()
    api_key = db.query(models.ApiKey).filter(models.ApiKey.key_hash == key_hash).first()

    row = models.Extraction(
        api_key_id=api_key.id,
        filename="test.pdf",
        status="ok",
        result={"total": "1.00"},
        model="test-model",
        content_sha256=hashlib.sha256(b"test content").hexdigest(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row.id


def test_owner_can_get_own_extraction(client, db, api_key_a):
    extraction_id = _insert_extraction_for(db, api_key_a)

    r = client.get(f"/extract/{extraction_id}", headers={"X-API-Key": api_key_a})
    assert r.status_code == 200
    assert r.json()["id"] == extraction_id


def test_other_key_gets_404_not_403(client, db, api_key_a, api_key_b):
    extraction_id = _insert_extraction_for(db, api_key_a)

    r = client.get(f"/extract/{extraction_id}", headers={"X-API-Key": api_key_b})
    assert r.status_code == 404