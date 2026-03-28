from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from fastapi.responses import StreamingResponse, JSONResponse
from database import get_db_connection, close_db_connection
from .schemas import QueryRequest, Subject, ChatMessage, FeedbackRequest
from .security import get_current_active_user, has_role, Role, user_rate_limit, ip_rate_limit
from core.retrieval.router import route_query
from ingestion import process_file_async
from infrastructure.feedback_loop import record_feedback, get_feedback_summary
from infrastructure.graph_maintenance import run_maintenance
from infrastructure.cache_manager import CacheManager
import shutil

router = APIRouter()

@router.get("/health", tags=["Health"])
async def health_check():
    return {"status": "ok"}

async def _sse_wrap(generator):
    """Wraps an async generator into proper Server-Sent Events format."""
    async for chunk in generator:
        yield f"data: {chunk}\n\n"
    yield "data: [DONE]\n\n"

@router.post("/subjects/{subject_id}/query", tags=["Query"], dependencies=[Depends(user_rate_limit(limit=10, window=60))])
async def run_query(subject_id: int, query: QueryRequest, user: dict = Depends(get_current_active_user)):
    stream = route_query(query.text, subject_id, enable_cache=query.features.enable_semantic_cache, enable_multi_hop=query.features.enable_multi_hop)
    return StreamingResponse(_sse_wrap(stream), media_type='text/event-stream')

@router.post("/subjects/{subject_id}/feedback", tags=["Feedback"])
async def submit_feedback(subject_id: int, feedback: FeedbackRequest, user: dict = Depends(get_current_active_user)):
    feedback_id = await record_feedback(
        subject_id=subject_id,
        query_text=feedback.query_text,
        response_text=feedback.response_text,
        rating=feedback.rating,
        comment=feedback.comment,
        correction=feedback.correction,
    )
    return JSONResponse(content={"feedback_id": feedback_id}, status_code=201)

@router.get("/subjects/{subject_id}/feedback", tags=["Feedback"], dependencies=[Depends(has_role(Role.ADMIN))])
async def get_subject_feedback(subject_id: int):
    summary = await get_feedback_summary(subject_id)
    return JSONResponse(content=summary)

@router.get("/subjects", tags=["Subjects"])
async def get_subjects(db = Depends(get_db_connection)):
    try:
        cursor = await db.execute("SELECT id, name FROM subjects")
        subjects = await cursor.fetchall()
        await cursor.close()
        return JSONResponse(content={"data": [dict(row) for row in subjects]})
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if db:
            await close_db_connection(db)


@router.post("/subjects", tags=["Subjects"], dependencies=[Depends(has_role(Role.ADMIN))])
async def create_subject(subject: Subject, db = Depends(get_db_connection)):
    try:
        cursor = await db.execute("INSERT INTO subjects (name, user_id) VALUES (?, ?)", (subject.name, 1))
        await db.commit()
        subject_id = cursor.lastrowid
        await cursor.close()
        return JSONResponse(content={"id": subject_id, "name": subject.name}, status_code=201)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if db:
            await close_db_connection(db)

@router.post("/subjects/{subject_id}/documents", tags=["Documents"])
async def create_upload_file(subject_id: int, file: UploadFile = File(...), db=Depends(get_db_connection)):
    file_path = f"uploads/{file.filename}"
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    try:
        cursor = await db.execute(
            "INSERT INTO documents (subject_id, file_name, file_path) VALUES (?, ?, ?)",
            (subject_id, file.filename, file_path)
        )
        await db.commit()
        await cursor.close()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if db:
            await close_db_connection(db)

    chunk_count = await process_file_async(file_path, subject_id)

    # Run graph maintenance after ingestion to update community summaries
    maintenance_result = run_maintenance(subject_id)

    return {
        "filename": file.filename,
        "log": "File processed and stored successfully",
        "chunk_count": chunk_count,
        "maintenance": maintenance_result,
    }

@router.post("/subjects/{subject_id}/maintenance", tags=["Maintenance"], dependencies=[Depends(has_role(Role.ADMIN))])
async def trigger_maintenance(subject_id: int):
    result = run_maintenance(subject_id)
    return JSONResponse(content=result)

@router.delete("/subjects/{subject_id}/cache", tags=["Cache"], dependencies=[Depends(has_role(Role.ADMIN))])
async def invalidate_cache(subject_id: int):
    cache = CacheManager(subject_id)
    cache.invalidate()
    return JSONResponse(content={"status": "cache invalidated", "subject_id": subject_id})

@router.post("/subjects/{subject_id}/cache/evict", tags=["Cache"], dependencies=[Depends(has_role(Role.ADMIN))])
async def evict_expired_cache(subject_id: int):
    cache = CacheManager(subject_id)
    cache.evict_expired()
    return JSONResponse(content={"status": "expired entries evicted", "subject_id": subject_id})

@router.get("/subjects/{subject_id}/documents", tags=["Documents"])
async def get_documents(subject_id: int, db = Depends(get_db_connection)):
    try:
        cursor = await db.execute("SELECT id, file_name FROM documents WHERE subject_id = ?", (subject_id,))
        documents = await cursor.fetchall()
        await cursor.close()
        return JSONResponse(content={"data": [dict(row) for row in documents]})
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if db:
            await close_db_connection(db)

@router.get("/subjects/{subject_id}/chathistory", tags=["Chat History"])
async def get_chat_history(subject_id: int, db = Depends(get_db_connection)):
    try:
        cursor = await db.execute("SELECT sender, message FROM chat_history WHERE subject_id = ?", (subject_id,))
        history = await cursor.fetchall()
        await cursor.close()
        return JSONResponse(content={"data": [dict(row) for row in history]})
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if db:
            await close_db_connection(db)

@router.post("/subjects/{subject_id}/chathistory", tags=["Chat History"])
async def save_chat_message(subject_id: int, message: ChatMessage, db = Depends(get_db_connection)):
    try:
        await db.execute("INSERT INTO chat_history (subject_id, sender, message) VALUES (?, ?, ?)",
                         (subject_id, message.sender, message.message))
        await db.commit()
        return JSONResponse(content={"status": "success"}, status_code=201)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if db:
            await close_db_connection(db)
