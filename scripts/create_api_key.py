import hashlib
import secrets
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))

from app.database import SessionLocal
from app.models import ApiKey

def create_api_key(name: str) -> str:
    key = "ie_" + secrets.token_urlsafe(32)
    key_hash = hashlib.sha256(key.encode()).hexdigest()

    db = SessionLocal()
    try:
        db.add(ApiKey(name=name, key_hash=key_hash))
        db.commit()
    finally:
        db.close()

    return key

if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: python scripts/create_api_key.py NAME")
        sys.exit(1)

    key = create_api_key(sys.argv[1])
    print(f"API key for '{sys.argv[1]}': {key}")
    print("Store it now - this is the only time it will be shown.")