from fastapi import FastAPI

from .mcp_server import remote_mcp
from .routers import extract

mcp_app = remote_mcp.http_app(path="/mcp")
app = FastAPI(title="Invoice Extractor", lifespan=mcp_app.lifespan)

@app.get("/health")
async def health():
    return {"status": "ok"}

app.include_router(extract.router)

app.mount("/", mcp_app)