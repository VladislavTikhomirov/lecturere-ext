from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from fastapi.responses import StreamingResponse, JSONResponse
from database import get_db_connection, close_db_connection
from .schemas import QueryRequest, Subject, ChatMessage, FeedbackRequest
from core.retrieval.router import route_query
from ingestion import process_file_async
from infrastructure.feedback_loop import record_feedback, get_feedback_summary
from infrastructure.graph_maintenance import run_maintenance, run_maintenance_async
from infrastructure.cache_manager import CacheManager
import shutil
import os
import json

_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_UPLOADS_DIR = os.path.join(_BACKEND_DIR, "uploads")
os.makedirs(_UPLOADS_DIR, exist_ok=True)

router = APIRouter()

@router.get("/health", tags=["Health"])
async def health_check():
    return {"status": "ok"}

async def _sse_wrap(generator):
    """Wraps an async generator into proper Server-Sent Events format."""
    async for chunk in generator:
        yield f"data: {chunk}\n\n"
    yield "data: [DONE]\n\n"

@router.post("/subjects/{subject_id}/query", tags=["Query"])
async def run_query(subject_id: int, query: QueryRequest, db=Depends(get_db_connection)):
    # Fetch the subject name so the pipeline can tailor answers to the discipline
    subject_name = None
    photo_paths = []
    try:
        cursor = await db.execute("SELECT name FROM subjects WHERE id = ?", (subject_id,))
        row = await cursor.fetchone()
        await cursor.close()
        subject_name = row["name"] if row else None

        # Look up photo paths if photo_ids were sent
        if query.photo_ids:
            placeholders = ",".join("?" for _ in query.photo_ids)
            cursor = await db.execute(
                f"SELECT processed_path FROM photos WHERE id IN ({placeholders}) AND subject_id = ?",
                (*query.photo_ids, subject_id),
            )
            rows = await cursor.fetchall()
            await cursor.close()
            photo_paths = [r["processed_path"] for r in rows if r["processed_path"]]
    except Exception:
        pass
    finally:
        if db:
            await close_db_connection(db)

    stream = route_query(
        query.text,
        subject_id,
        subject_name=subject_name,
        enable_cache=query.features.enable_semantic_cache,
        enable_multi_hop=query.features.enable_multi_hop,
        photo_paths=photo_paths,
    )
    return StreamingResponse(_sse_wrap(stream), media_type='text/event-stream')

@router.post("/subjects/{subject_id}/feedback", tags=["Feedback"])
async def submit_feedback(subject_id: int, feedback: FeedbackRequest):
    feedback_id = await record_feedback(
        subject_id=subject_id,
        query_text=feedback.query_text,
        response_text=feedback.response_text,
        rating=feedback.rating,
        comment=feedback.comment,
        correction=feedback.correction,
    )
    return JSONResponse(content={"feedback_id": feedback_id}, status_code=201)

@router.get("/subjects/{subject_id}/feedback", tags=["Feedback"])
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


@router.post("/subjects", tags=["Subjects"])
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

@router.delete("/subjects/{subject_id}", tags=["Subjects"])
async def delete_subject(subject_id: int):
    """Clean up LanceDB, persistent graph, and uploads when a subject is deleted."""
    import shutil as _shutil

    from core.retrieval.isolation import subject_db_path, subject_graph_path

    lance_dir = subject_db_path(subject_id)
    if os.path.exists(lance_dir):
        _shutil.rmtree(lance_dir, ignore_errors=True)

    graph_file = subject_graph_path(subject_id)
    if os.path.exists(graph_file):
        try:
            os.remove(graph_file)
        except OSError:
            pass

    return JSONResponse(content={"status": "deleted", "subject_id": subject_id})

@router.post("/subjects/{subject_id}/documents", tags=["Documents"])
async def create_upload_file(subject_id: int, file: UploadFile = File(...)):
    file_path = os.path.join(_UPLOADS_DIR, file.filename)
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    # Note: the DB record is created by the Express server before proxying here.
    # This endpoint only handles file storage + ingestion.

    chunk_count = await process_file_async(file_path, subject_id)

    # Run graph maintenance after ingestion to update community summaries.
    # Use the async variant so the heavy CPU/LLM work runs off the event loop.
    maintenance_result = await run_maintenance_async(subject_id)

    return {
        "filename": file.filename,
        "log": "File processed and stored successfully",
        "chunk_count": chunk_count,
        "maintenance": maintenance_result,
    }

@router.post("/subjects/{subject_id}/photos", tags=["Photos"])
async def upload_photo(subject_id: int, file: UploadFile = File(...)):
    """Process and store a photo upload. Skips the text/vector pipeline."""
    from tools.photo_ingestor import process_photo

    try:
        result = await process_photo(file)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    return JSONResponse(content={
        "original_path": result["original_path"],
        "processed_path": result["processed_path"],
        "thumbnail_path": result["thumbnail_path"],
        "metadata": result["metadata"],
        "original_filename": result["original_filename"],
    })

@router.get("/subjects/{subject_id}/graph", tags=["Graph"])
async def get_subject_graph(subject_id: int):
    """Return concept graph data for visualization (nodes, edges, communities, stats)."""
    from infrastructure.graph_maintenance import _load_chunks, _build_full_graph, detect_communities
    import numpy as np

    try:
        chunks = _load_chunks(subject_id)
    except Exception as e:
        return JSONResponse(content={"nodes": [], "edges": [], "communities": [], "stats": {"concepts": 0, "edges": 0, "communities": 0, "documents": 0, "chunks": 0}})

    if not chunks:
        return JSONResponse(content={"nodes": [], "edges": [], "communities": [], "stats": {"concepts": 0, "edges": 0, "communities": 0, "documents": 0, "chunks": 0}})

    graph = _build_full_graph(chunks)
    communities = detect_communities(graph)

    # Build community membership map
    community_map = {}
    for cidx, members in enumerate(communities):
        for vidx in members:
            community_map[vidx] = cidx

    # Count documents (unique sources)
    sources = set()
    for c in chunks:
        src = c.get("source", "")
        if src and src != "__community_summary__":
            sources.add(src)

    # Count how many chunks reference each concept
    from collections import Counter
    concept_chunk_count = Counter()
    for chunk in chunks:
        raw = chunk.get("concepts")
        if raw is not None:
            try:
                for concept in (list(raw) if hasattr(raw, '__iter__') and not isinstance(raw, str) else []):
                    concept_chunk_count[concept] += 1
            except (TypeError, ValueError):
                pass

    # Nodes
    nodes = []
    for i in range(graph.vcount()):
        name = graph.vs[i]["name"]
        nodes.append({
            "id": i,
            "label": name,
            "community": community_map.get(i, 0),
            "degree": graph.degree(i),
            "mentions": concept_chunk_count.get(name, 1),
        })

    # Edges
    edges = []
    for e in graph.es:
        weight = e["weight"] if "weight" in e.attributes() else 1
        edges.append({
            "source": e.source,
            "target": e.target,
            "weight": int(weight) if isinstance(weight, (int, float, np.integer, np.floating)) else 1,
        })

    stats = {
        "concepts": graph.vcount(),
        "edges": graph.ecount(),
        "communities": len(communities),
        "documents": len(sources),
        "chunks": len([c for c in chunks if c.get("source") != "__community_summary__"]),
    }

    return JSONResponse(content={"nodes": nodes, "edges": edges, "communities": len(communities), "stats": stats})

@router.post("/subjects/{subject_id}/maintenance", tags=["Maintenance"])
async def trigger_maintenance(subject_id: int):
    result = await run_maintenance_async(subject_id)
    return JSONResponse(content=result)

@router.delete("/subjects/{subject_id}/cache", tags=["Cache"])
async def invalidate_cache(subject_id: int):
    cache = CacheManager(subject_id)
    cache.invalidate()
    return JSONResponse(content={"status": "cache invalidated", "subject_id": subject_id})

@router.post("/subjects/{subject_id}/cache/evict", tags=["Cache"])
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
