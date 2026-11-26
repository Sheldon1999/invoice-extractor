from fastapi import FastAPI

app = FastAPI(title="Invoice Extractor")

@app.get("/health")
async def health():
    return {"status": "ok"}