from fastapi import FastAPI
from .routers import extract

app = FastAPI(title="Invoice Extractor")

@app.get("/health")
async def health():
    return {"status": "ok"}

app.include_router(extract.router)