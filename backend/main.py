from fastapi import FastAPI, File, UploadFile, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, JSONResponse
import shutil
from ingestion import process_file
from rag import query_and_get_answer
from graphrag import query_and_get_answer as query_and_get_answer_optimized
from pydantic import BaseModel
import asyncio
from dotenv import load_dotenv
from database import get_db_connection, create_tables, close_db_connection
from observability import setup_metrics, setup_tracing, setup_logging

# Load environment variables from .env file
load_dotenv()

class Query(BaseModel):
    query: str

class Subject(BaseModel):
    name: str

app = FastAPI()

@app.on_event("startup")
async def startup():
    await create_tables()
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

@app.get("/api/subjects")
async def get_subjects(db = Depends(get_db_connection)):
    try:
        cursor = await db.execute("SELECT id, name FROM subjects")
        subjects = await cursor.fetchall()
        await cursor.close()
        return JSONResponse(content={"data": [dict(row) for row in subjects]})
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        await close_db_connection(db)

@app.post("/api/subjects")
async def create_subject(subject: Subject, db = Depends(get_db_connection)):
    try:
        # Assuming a user_id of 1 for now, this should be replaced with actual user management
        cursor = await db.execute("INSERT INTO subjects (name, user_id) VALUES (?, ?)", (subject.name, 1))
        await db.commit()
        subject_id = cursor.lastrowid
        await cursor.close()
        return JSONResponse(content={"id": subject_id, "name": subject.name}, status_code=201)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        await close_db_connection(db)

@app.get("/")
def read_root():
    return {"message": "Lecturer backend is running"}

@app.post("/api/subjects/{subject_id}/documents")
async def create_upload_file(subject_id: int, file: UploadFile, db=Depends(get_db_connection)):
    file_path = f"uploads/{file.filename}"
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    try:
        # Save document info to the database
        cursor = await db.execute(
            "INSERT INTO documents (subject_id, file_name, file_path) VALUES (?, ?, ?)",
            (subject_id, file.filename, file_path)
        )
        await db.commit()
        await cursor.close()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        await close_db_connection(db)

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

@app.get("/api/subjects/{subject_id}/documents")
async def get_documents(subject_id: int, db = Depends(get_db_connection)):
    try:
        cursor = await db.execute("SELECT id, file_name FROM documents WHERE subject_id = ?", (subject_id,))
        documents = await cursor.fetchall()
        await cursor.close()
        return JSONResponse(content={"data": [dict(row) for row in documents]})
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        await close_db_connection(db)

@app.get("/api/subjects/{subject_id}/chathistory")
async def get_chat_history(subject_id: int, db = Depends(get_db_connection)):
    try:
        cursor = await db.execute("SELECT sender, message FROM chat_history WHERE subject_id = ?", (subject_id,))
        history = await cursor.fetchall()
        await cursor.close()
        return JSONResponse(content={"data": [dict(row) for row in history]})
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        await close_db_connection(db)

class ChatMessage(BaseModel):
    sender: str
    message: str

@app.post("/api/subjects/{subject_id}/chathistory")
async def save_chat_message(subject_id: int, message: ChatMessage, db = Depends(get_db_connection)):
    try:
        await db.execute("INSERT INTO chat_history (subject_id, sender, message) VALUES (?, ?, ?)",
                         (subject_id, message.sender, message.message))
        await db.commit()
        return JSONResponse(content={"status": "success"}, status_code=201)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        await close_db_connection(db)