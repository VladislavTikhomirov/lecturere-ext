# 04 — Website

## Overview

The website is an Express.js application (`website/server.js`) that serves as the user-facing frontend and authentication gateway. It manages users, sessions, and proxies all backend API calls.

## Stack

- **Runtime**: Node.js + Express
- **Database**: SQLite (`website/database.js`)
- **Auth**: JWT stored in httpOnly cookies (`jsonwebtoken` + `cookie-parser`)
- **Passwords**: bcrypt hashing
- **Email**: Nodemailer (verification codes, password resets)
- **File uploads**: Multer
- **Backend proxy**: `node-fetch` + `form-data`

## Pages

| Route | File | Description |
|---|---|---|
| `/` | `public/index.html` | Landing page |
| `/login` | `public/login.html` | Login form |
| `/register` | `public/register.html` | Registration form |
| `/forgot-password` | `public/forgot-password.html` | Password reset flow |
| `/explore-features` | `public/explore-features.html` | Features overview |
| `/subjects` | `public/subjects.html` | Subject management + chat interface |
| `/account` | `public/account.html` | Account settings |
| `/admin` | `public/admin.html` | Admin panel (requires auth) |

## Subjects & Chat Interface (`subjects.html` / `subjects.js`)

The main application page where users:

1. **Create and manage subjects** — each subject is an isolated knowledge base
2. **Upload documents** — files are stored locally and proxied to the backend for ingestion
3. **Chat with the AI** — queries stream back as SSE
4. **Provide feedback** — thumbs up/down buttons on bot messages

### Feature Flag Toggles

The chat form includes two checkboxes:
- **Cache** (`enable_semantic_cache`) — enables semantic query caching
- **Multi-hop** (`enable_multi_hop`) — forces complex multi-hop retrieval

### SSE Parsing

The chat interface reads streaming responses by:
1. Using `response.body.getReader()` with `TextDecoder`
2. Splitting on newlines, filtering for `data: ` prefixed lines
3. Stripping the prefix and appending to the chat bubble
4. Stopping on `[DONE]`

### Feedback UI

After each bot message, thumbs-up/down buttons appear. Clicking sends `POST /api/subjects/:id/feedback` with `query_text`, `response_text`, and `rating` (1 or -1).

## Admin Panel (`admin.html` / `admin.js`)

A protected page for administrative operations:

1. **Select a subject** from a dropdown
2. **Run Maintenance** — triggers community detection and LLM summarisation
3. **Evict Expired Cache** — removes stale cache entries
4. **Invalidate All Cache** — drops the semantic cache for the subject
5. **Load Feedback** — displays feedback summary as JSON

## Proxy Architecture

```
Browser / Extension ──► Express (port 3000) ──► FastAPI (port 8000)
                          │ auth check              │ no auth
                          │ JWT cookie              │ CORS: localhost:3000 only
```

The backend URL is configurable via `BACKEND_URL` (default: `http://127.0.0.1:8000`).

### Document Upload Proxy

1. Express saves the file to `uploads/` and inserts a record in SQLite
2. Express re-uploads the file to the backend via `POST /api/subjects/:id/documents`
3. Backend runs ingestion + graph maintenance
4. Express returns the result to the client

### Query Proxy

Express receives `POST /api/subjects/:id/query/optimized`, translates the request body (`query` → `text`, feature flags into `features` object), and pipes the SSE stream to the client.

## Database

The website owns the SQLite database (`website/db.sqlite`). Tables:

- `users` — id, firstname, lastname, email, password (bcrypt), is_verified, verification_code, new_email, marketing
- `subjects` — id, user_id (FK), name
- `documents` — id, subject_id (FK), file_name, file_path, uploaded_at
- `chat_history` — id, subject_id (FK), user_id (FK), message, sender, timestamp

The Python backend shares this database via `DATABASE_PATH` env var (default: `../website/db.sqlite`).

## Environment Variables

| Variable | Required | Description |
|---|---|---|
| `JWT_SECRET` | Yes | Secret for signing JWT tokens |
| `EMAIL_HOST` | Yes | SMTP host |
| `EMAIL_PORT` | Yes | SMTP port |
| `EMAIL_USER` | Yes | SMTP username |
| `EMAIL_PASS` | Yes | SMTP password |
| `BACKEND_URL` | No | Python backend URL (default: `http://127.0.0.1:8000`) |
| `NODE_ENV` | No | Set to `production` for secure cookies |
