import logging
import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.routes import router as api_router
from database import create_tables
from infrastructure.feedback_loop import ensure_feedback_tables
from infrastructure.observability import setup_logging, setup_metrics, setup_tracing

load_dotenv()

logger = logging.getLogger(__name__)

# Paths that bypass the internal-token check (health, docs, openapi)
_PUBLIC_PATHS = {"/", "/health", "/api/v1/health", "/docs", "/redoc", "/openapi.json"}
_INTERNAL_TOKEN_HEADER = "X-Internal-Token"


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not os.environ.get("INTERNAL_API_TOKEN"):
        raise RuntimeError("INTERNAL_API_TOKEN must be set")
    await create_tables()
    await ensure_feedback_tables()
    yield


app = FastAPI(
    title="Lecturer Backend",
    description="Backend for the Lecturer Q&A application",
    version="0.1.0",
    lifespan=lifespan,
)

_cors_origins = [
    o.strip()
    for o in os.environ.get("CORS_ORIGINS", "http://localhost:3000").split(",")
    if o.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

setup_logging()
setup_metrics(app)
setup_tracing(app)


@app.middleware("http")
async def internal_token_guard(request: Request, call_next):
    """Reject any request to API routes that lacks the shared internal token."""
    path = request.url.path
    if path in _PUBLIC_PATHS or not path.startswith("/api/"):
        return await call_next(request)

    expected = os.environ.get("INTERNAL_API_TOKEN")
    if not expected:
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"error": "Server misconfigured: INTERNAL_API_TOKEN not set"},
        )
    provided = request.headers.get(_INTERNAL_TOKEN_HEADER)
    if not provided or provided != expected:
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"error": "Missing or invalid internal token"},
        )
    return await call_next(request)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error processing %s", request.url.path)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"error": "Internal server error"},
    )


@app.get("/")
def read_root():
    return {"message": "Lecturer backend is running"}


app.include_router(api_router, prefix="/api/v1")
