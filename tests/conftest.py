import os

# Must happen before any `from app ...` import — Settings() is built once,
# at first import, and cached. Import app.config (or anything that imports it)
# before this runs and these overrides are silently ignored.
os.environ["DATABASE_URL"] = "postgresql+psycopg://postgres:password123@localhost:5432/invoices_test"
os.environ["LLM_BASE_URL"] = "http://127.0.0.1:9/v1"  # dead address, on purpose

import pytest
from fastapi.testclient import TestClient

from app.database import Base, SessionLocal, engine
from app.main import app
from scripts.create_api_key import create_api_key


@pytest.fixture(scope="session", autouse=True)
def _tables():
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture(autouse=True)
def _clean_tables():
    # Runs before each test, not after: a crashed previous run still leaves
    # a clean slate for the next one, instead of compounding leftover rows.
    with engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())
    yield


@pytest.fixture
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def api_key_a() -> str:
    return create_api_key("test-a")


@pytest.fixture
def api_key_b() -> str:
    return create_api_key("test-b")


@pytest.fixture
def client():
    with TestClient(app) as c:   # drives mcp_app.lifespan — required, app.mount'd MCP app needs it started
        yield c