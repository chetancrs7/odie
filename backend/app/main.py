"""FastAPI application entrypoint."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import health
from app.core.config import get_settings

LOCAL_FRONTEND_ORIGIN = "http://localhost:5173"

settings = get_settings()

app = FastAPI(title="Odie API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    # A set, because both values are the same in local development.
    allow_origins=sorted({settings.frontend_origin, LOCAL_FRONTEND_ORIGIN}),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router, prefix="/api/v1")


@app.get("/")
def root() -> dict[str, str]:
    """Identify the service and point to its interactive docs."""
    return {"name": "Odie API", "docs": "/docs"}
