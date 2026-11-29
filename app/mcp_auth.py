import hashlib

import anyio.to_thread
from fastmcp.server.auth import AccessToken, TokenVerifier

from . import models
from .database import SessionLocal

class ApiKeyVerifier(TokenVerifier):
    async def verify_token(self, token: str) -> AccessToken | None:
        return await anyio.to_thread.run_sync(self._lookup, token)

    def _lookup(self, token: str) -> AccessToken | None:
        key_hash = hashlib.sha256(token.encode()).hexdigest()
        with SessionLocal() as db:
            api_key = db.query(models.ApiKey).filter(models.ApiKey.key_hash == key_hash).first()

            if api_key is None:
                return None

        return AccessToken(token=token, client_id=str(api_key.id), scopes=[])
