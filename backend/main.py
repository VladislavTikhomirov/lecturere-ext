from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv
from database import create_tables
from infrastructure.observability import setup_metrics, setup_tracing, setup_logging
from infrastructure.feedback_loop import ensure_feedback_tables
from api.routes import router as api_router
from api.security import ip_rate_limit, seed_default_admin

# Load environment variables from .env file
load_dotenv()

app = FastAPI(
    title="Lecturer Backend",
    description="Backend for the Lecturer Q&A application",
    version="0.1.0",
    dependencies=[Depends(ip_rate_limit(limit=1000, window=60))]
)

@app.on_event("startup")
async def startup():
    await create_tables()
    await ensure_feedback_tables()
    await seed_default_admin()
    setup_logging()
    setup_metrics(app)
    setup_tracing(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allows all origins
    allow_credentials=True,
    allow_methods=["*"],  # Allows all methods
    allow_headers=["*"],  # Allows all headers
)

@app.get("/")
def read_root():
    return {"message": "Lecturer backend is running"}

app.include_router(api_router, prefix="/api")