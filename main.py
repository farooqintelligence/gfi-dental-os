from fastapi import FastAPI
from app.api.v1.agents import router as agents_router
from app.api.v1.enterprise import router as enterprise_router
from app.api.v1.ecah import router as ecah_router

app = FastAPI(title="GFI Dental OS API")
app.include_router(agents_router)
app.include_router(enterprise_router)
app.include_router(ecah_router)

@app.get("/")
def root():
    return {"status": "online", "system": "GFI Dental OS Enterprise Agent Core"}
