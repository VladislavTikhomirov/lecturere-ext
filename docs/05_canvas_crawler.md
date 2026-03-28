# 05 — Canvas Crawler (Chrome Extension)

## Overview

The Canvas Crawler is a Chrome extension (`canvas-crawler/`) that allows users to scrape document links from Canvas LMS pages and upload them to a Lecturer subject. It also provides a mini query interface for asking questions directly from the browser.

## Components

| File | Description |
|---|---|
| `manifest.json` | Chrome extension manifest (Manifest V3) |
| `background.js` | Service worker — handles crawl messages, injects content script |
| `content.js` | Content script — scrapes document links from the active tab |
| `popup/popup.html` | Extension popup UI |
| `popup/popup.js` | Popup logic — auth, subjects, upload, query |
| `popup/popup.css` | Popup styles |

## User Flow

1. **Login** — The popup checks session validity against `http://localhost:3000/api/session`. If no session, shows a login form that posts to `http://localhost:3000/login`.
2. **Select Subject** — After login, lists subjects from `/api/subjects`. The selected subject is stored in `chrome.storage.local`.
3. **Crawl & Upload** — On a Canvas page, clicking "Crawl Webpage" injects the content script which finds all document links (PDF, DOCX, PPTX, TXT). Each file is downloaded in the browser and uploaded to `http://localhost:3000/api/subjects/:id/documents`.
4. **Manual Upload** — Users can also upload individual files via a file picker.
5. **Query** — A text input lets users ask questions. Queries go to `http://localhost:3000/api/subjects/:id/query/optimized` with SSE streaming.

## Crawling Logic (`background.js` / `content.js`)

### Content Script
Injected into the active tab. Finds all `<a>` elements with `href` attributes and filters for supported file extensions: `.pdf`, `.docx`, `.pptx`, `.txt`.

Returns an array of `{ url, title }` objects.

### Background Script
Receives `crawlPage` messages from the popup, injects the content script into the target tab, and relays the results back.

## Feature Flags

The popup includes two checkboxes matching the website chat interface:
- **Cache** (`toggle-cache-ext`) — `enable_semantic_cache`
- **Multi-hop** (`toggle-multi-hop-ext`) — `enable_multi_hop`

These are included in the query request body.

## SSE Parsing

The extension parses streaming query responses using the same approach as the website:
1. `response.body.getReader()` + `TextDecoder`
2. Split on newlines, filter `data: ` prefixed lines
3. Strip prefix and append to the answer div
4. Stop on `[DONE]`

## Communication

All API calls go through the Express server (`http://localhost:3000`), not directly to the Python backend. Authentication uses the same cookie-based JWT system — `credentials: 'include'` on all fetch calls.

## Session Handling

If any API call returns 401 or 403, the extension clears the stored subject from `chrome.storage.local` and shows the login view with an "expired session" alert.
