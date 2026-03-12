from fastapi import FastAPI, File, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
import shutil
from ingestion import process_file
from rag import query_and_get_answer
from graphrag import query_and_get_answer as query_and_get_answer_optimized
from pydantic import BaseModel
import asyncio
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

class Query(BaseModel):
    query: str

app = FastAPI()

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

@app.post("/subjects/{subject_id}/uploadfile/")
async def create_upload_file(subject_id: int, file: UploadFile):
    file_path = f"uploads/{file.filename}"
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
    
    chunk_count = process_file(file_path, subject_id)

    return {
        "filename": file.filename,
        "log": "File processed and stored successfully",
        "chunk_count": chunk_count
    }

async def stream_wrapper(query: str):
    """A wrapper to print chunks as they are generated for the original RAG."""
    stream = query_and_get_answer(query)
    for chunk in stream:
        print(chunk, end="", flush=True)
        yield chunk
        await asyncio.sleep(0.01) # small delay to allow printing

@app.post("/query/")
async def run_query(query: Query):
    return StreamingResponse(stream_wrapper(query.query), media_type='text/event-stream')

async def stream_wrapper_optimized(query: str, subject_id: int):
    """A wrapper to print chunks as they are generated for the optimized GraphRAG."""  
    stream = query_and_get_answer_optimized(query, subject_id)
    async for chunk in stream:
        print(chunk, end="", flush=True)
        yield chunk
        await asyncio.sleep(0.01) # small delay to allow printing

@app.post("/subjects/{subject_id}/query/optimized")
async def run_query_optimized(subject_id: int, query: Query):
    return StreamingResponse(stream_wrapper_optimized(query.query, subject_id), media_type='text/event-stream')