# 03 — API Endpoints

## Architecture

The system uses a two-tier architecture:

- **Express server** (`website/server.js`, port 3000) — Owns authentication, serves the frontend, and proxies API calls to the backend. All client-facing requests go through Express.
- **FastAPI backend** (`backend/`, port 8000) — Internal-only. Handles RAG queries, ingestion, cache, feedback, and maintenance. CORS locked to `http://localhost:3000`.

Clients (website and Chrome extension) always talk to Express. Express authenticates via JWT cookies then proxies to the backend.

---

## Express Server Endpoints (port 3000)

### Authentication

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/register` | No | Register a new user account |
| POST | `/verify` | No | Verify email with OTP code |
| POST | `/login` | No | Login, sets `auth_token` httpOnly cookie |
| POST | `/logout` | No | Clears auth cookie |
| POST | `/forgot-password` | No | Send password reset code |
| POST | `/reset-password` | No | Reset password with OTP |
| GET | `/api/session` | Yes | Check session validity, returns user data |

### Account Management

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/account/name` | Yes | Update first/last name |
| POST | `/account/email` | Yes | Initiate email change (sends OTP) |
| POST | `/account/email/verify` | Yes | Confirm email change with OTP |
| POST | `/account/password` | Yes | Change password |

### Subjects

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/api/subjects` | Yes | List subjects for current user |
| POST | `/api/subjects` | Yes | Create a new subject |

### Documents

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/api/subjects/:id/documents` | Yes | List documents in a subject |
| POST | `/api/subjects/:id/documents` | Yes | Upload a document (multipart `document` field). Saves to SQLite, then proxies to backend for ingestion. |

### Chat History

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/api/subjects/:id/chathistory` | Yes | Get chat history (filtered by user) |
| POST | `/api/subjects/:id/chathistory` | Yes | Save a chat message |

### Query (Proxy)

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/api/subjects/:id/query/optimized` | Yes | Proxy to backend query endpoint. Streams SSE response. |

**Request body:**
```json
{
  "query": "What is photosynthesis?",
  "enable_semantic_cache": true,
  "enable_multi_hop": false
}
```

Express translates this to the backend format:
```json
{
  "text": "What is photosynthesis?",
  "features": {
    "enable_semantic_cache": true,
    "enable_multi_hop": false
  }
}
```

**Response:** Server-Sent Events stream (see SSE format below).

### Feedback (Proxy)

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/api/subjects/:id/feedback` | Yes | Submit feedback (proxied to backend) |
| GET | `/api/subjects/:id/feedback` | Yes | Get feedback summary (proxied to backend) |

### Admin (Proxy)

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/admin` | Yes | Serve admin panel HTML |
| POST | `/api/subjects/:id/maintenance` | Yes | Trigger graph maintenance |
| DELETE | `/api/subjects/:id/cache` | Yes | Invalidate all cache for subject |
| POST | `/api/subjects/:id/cache/evict` | Yes | Evict expired cache entries |

---

## FastAPI Backend Endpoints (port 8000)

All endpoints are prefixed with `/api`. No authentication — the backend trusts Express as the gateway.

### Health

| Method | Path | Description |
|---|---|---|
| GET | `/api/health` | Returns `{"status": "ok"}` |

### Query

| Method | Path | Description |
|---|---|---|
| POST | `/api/subjects/{subject_id}/query` | Run RAG query. Returns SSE stream. |

**Request body** (`QueryRequest`):
```json
{
  "text": "query string",
  "features": {
    "enable_semantic_cache": false,
    "enable_multi_hop": false
  }
}
```

### Documents

| Method | Path | Description |
|---|---|---|
| GET | `/api/subjects/{subject_id}/documents` | List documents |
| POST | `/api/subjects/{subject_id}/documents` | Upload and ingest a file (multipart `file` field). Runs async ingestion + graph maintenance. |

**Upload response:**
```json
{
  "filename": "lecture.pdf",
  "log": "File processed and stored successfully",
  "chunk_count": 42,
  "maintenance": { "status": "ok", "communities": 5, "summaries_generated": 3 }
}
```

### Subjects

| Method | Path | Description |
|---|---|---|
| GET | `/api/subjects` | List all subjects |
| POST | `/api/subjects` | Create a subject |

### Chat History

| Method | Path | Description |
|---|---|---|
| GET | `/api/subjects/{subject_id}/chathistory` | Get chat history |
| POST | `/api/subjects/{subject_id}/chathistory` | Save a message |

### Feedback

| Method | Path | Description |
|---|---|---|
| POST | `/api/subjects/{subject_id}/feedback` | Submit feedback |
| GET | `/api/subjects/{subject_id}/feedback` | Get feedback summary |

**Feedback request body** (`FeedbackRequest`):
```json
{
  "query_text": "What is DNA?",
  "response_text": "DNA is...",
  "rating": 1,
  "comment": "Great answer!",
  "correction": null
}
```

### Cache Management

| Method | Path | Description |
|---|---|---|
| DELETE | `/api/subjects/{subject_id}/cache` | Invalidate all cached entries |
| POST | `/api/subjects/{subject_id}/cache/evict` | Evict expired entries |

### Graph Maintenance

| Method | Path | Description |
|---|---|---|
| POST | `/api/subjects/{subject_id}/maintenance` | Run full maintenance cycle |

---

## SSE Streaming Format

All query endpoints return Server-Sent Events:

```
data: chunk of text\n\n
data: more text\n\n
data: [DONE]\n\n
```

Clients should:
1. Read lines starting with `data: `
2. Strip the `data: ` prefix
3. Stop when receiving `[DONE]`

## Authentication Flow

1. User logs in via Express (`POST /login`)
2. Express sets an `auth_token` httpOnly cookie (JWT, 1 hour expiry)
3. All subsequent requests include the cookie (`credentials: 'include'`)
4. Express `verifyToken` middleware validates the JWT
5. Express proxies to the backend without forwarding auth
