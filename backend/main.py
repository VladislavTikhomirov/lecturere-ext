from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv
from database import create_tables
from infrastructure.observability import setup_metrics, setup_tracing, setup_logging
from infrastructure.feedback_loop import ensure_feedback_tables
from api.routes import router as api_router

# Load environment variables from .env file
load_dotenv()

app = FastAPI(
    title="Lecturer Backend",
    description="Backend for the Lecturer Q&A application",
    version="0.1.0",
)

@app.on_event("startup")
async def startup():
    await create_tables()
    await ensure_feedback_tables()
    setup_logging()
    setup_metrics(app)
    setup_tracing(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],  # Only allow Express proxy
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
def read_root():
    return {"message": "Lecturer backend is running"}

app.include_router(api_router, prefix="/api")