# Agent Instruction Set — Lecturer Extension

**Audience:** an autonomous coding agent (e.g. Claude Code) operating on the
`lecturere-ext` repository.

**Scope:** two stages only — (A) patch all known bugs, (B) implement the
per-subject Graph RAG vision and supporting architecture.

**Hard ordering rule:** Do **not** begin any Stage B task until **every** Stage A
task is complete and its acceptance criteria pass. Bugs are patched before
architectural work begins. If a Stage A task cannot be completed, stop and report
rather than proceeding to Stage B.

**Working method per task:**
1. Read the target file(s) fully before editing.
2. Make the change.
3. Verify against the acceptance criteria.
4. Do not introduce new dependencies without noting them in the task report.
5. Preserve existing behaviour unless the task explicitly changes it.

---

## STAGE A — Bug Patches (blocking)

### A1 — Remove open user-dump route
- **File:** `website/server.js`
- **Action:** Delete the `GET /users` route entirely.
- **Accept:** No route returns the users table without auth. Grep for `"select * from users"` returns nothing.

### A2 — Backend authentication / subject ownership
- **Files:** `website/server.js`, `backend/api/routes.py`, `backend/api/security.py`
- **Action:**
  1. In every Node route that proxies to Python with a `subject_id`, verify the
     authenticated user owns that subject before proxying (pattern already exists on
     some routes — make it universal).
  2. Add a shared secret header (`X-Internal-Token`, value from env) on all Node→Python
     requests. Python rejects any request missing/mismatching it.
- **Accept:** A request for a `subject_id` the user does not own returns 403/404 and
  never reaches retrieval. Direct calls to the Python service without the internal token
  are rejected.

### A3 — Cryptographically secure verification codes
- **File:** `website/server.js`
- **Action:** Replace all `Math.random()`-based code generation with
  `crypto.randomBytes(3).toString('hex').toUpperCase()`.
- **Accept:** No `Math.random()` remains in auth/code paths.

### A4 — Rate limiting on auth routes
- **File:** `website/server.js`
- **Action:** Add `express-rate-limit` to `/login`, `/register`, `/forgot-password`
  (e.g. 10 requests / 15 min / IP).
- **Accept:** Exceeding the limit returns 429.
- **Note:** adds dependency `express-rate-limit`.

### A5 — Remove email enumeration
- **File:** `website/server.js`
- **Action:** `/forgot-password` always returns a generic success message regardless of
  whether the email exists.
- **Accept:** Response body and status are identical for known and unknown emails.

### A6 — Fail fast on missing secrets
- **File:** `website/server.js`
- **Action:** On startup, throw if `JWT_SECRET` (and the new internal token) are unset.
- **Accept:** Server refuses to boot without required secrets.

### A7 — Upload limits on document route
- **File:** `website/server.js`
- **Action:** Add file size limit and MIME/type filter to the document upload route
  (mirror the existing `photoUpload` config; allow pdf, docx, pptx, txt).
- **Accept:** Oversized or disallowed-type document uploads are rejected with 400.

### A8 — Modernise FastAPI startup
- **File:** `backend/main.py`
- **Action:** Replace deprecated `@app.on_event("startup")` with a `lifespan` context
  manager. Make CORS origins read from an env var. Add a global exception handler that
  returns clean JSON (no stack traces). Add `/api/v1` versioning prefix.
- **Accept:** No deprecation warning on boot; unhandled errors return generic JSON;
  CORS origin is configurable.

### A9 — Feedback module hardening
- **File:** `infrastructure/feedback_loop.py`
- **Action:**
  - Execute `PRAGMA foreign_keys = ON` after each `aiosqlite.connect`.
  - Validate `rating` within range (0–5) before insert; raise `ValueError` otherwise.
  - Add `CREATE INDEX IF NOT EXISTS idx_feedback_subject ON query_feedback(subject_id)`
    in `ensure_feedback_tables`.
  - Rename the misleading `limit` param in `get_feedback_summary` to `low_rated_limit`.
- **Accept:** FK violations are enforced; out-of-range ratings rejected; index exists.

### A10 — Graph maintenance performance + safety
- **File:** `infrastructure/graph_maintenance.py`
- **Action:**
  - **Replace the O(n²) pairing in `_build_full_graph`** with per-chunk pairwise
    co-occurrence (iterate concept pairs *within each chunk* only).
  - Move `SentenceTransformer(EMBEDDING_MODEL)` to module-level load.
  - Wrap each community summarisation in try/except (one failure must not abort the run).
  - Add a timeout to `ollama.generate`.
  - Ensure the full cycle runs off the event loop (background task / `asyncio.to_thread`).
- **Accept:** Build complexity is O(pairs-per-chunk), not O(total-concepts²); embedding
  model loads once; a single failed community is skipped, not fatal.

### A11 — Graph builder correctness
- **File:** `core/indexing/graph_builder.py`
- **Action:**
  - Assign edge attributes as whole lists after `add_edges` (not by positional index).
  - Deduplicate `source_chunk_ids` per node.
  - Return an empty graph cleanly when there are no concepts.
  - Normalise concept names consistently (`.strip().lower()`).
- **Accept:** Edge attributes always align with edges; no duplicate chunk IDs; empty
  input does not raise; casing no longer creates duplicate nodes.

### A12 — Router fixes
- **File:** `core/retrieval/router.py`
- **Action:**
  - Remove the duplicate `classify_query` call; classify once and reuse.
  - Move blocking Ollama calls (`_analyse_images`, `_think_aloud`, generation) off the
    event loop via `asyncio.to_thread`.
  - Wrap strategy dispatch in try/except with graceful fallback to top-N vector results
    and a STATUS message.
  - Add an overall pipeline timeout.
- **Accept:** One classification per request; event loop not blocked; a graph-strategy
  exception degrades gracefully instead of hanging the stream.

### A13 — Logging + housekeeping
- **Files:** all backend modules
- **Action:** Replace `print()` with the logger from `observability.py`. Add `.DS_Store`
  to `.gitignore` and remove it from the tree.
- **Accept:** No `print(` in backend source; `.DS_Store` untracked.

### Stage A exit gate
All of A1–A13 complete and verified. Produce a short report listing each task, the files
touched, and any new dependencies. **Only then proceed to Stage B.**

---

## STAGE B — Vision & Architecture: Per-Subject Graph RAG

### B0 — The vision (context for all Stage B work)
Each subject (module) has its **own isolated, persistent, growing knowledge graph**.
A query against subject X must only ever touch subject X's graph and vectors — zero
cross-contamination between subjects. The graph and vector store grow as the user uploads
more material, and periodically self-organise via community detection. The generation
model is **pluggable** (local Ollama ↔ cloud API) because retrieval is the value, not the
model.

### B1 — Enforce hard per-subject isolation
- **Goal:** Make subject scoping a structural guarantee, not a convention.
- **Action:**
  - Confirm every LanceDB table is keyed per subject (`{subject_id}.db` / per-subject
    table). Document the storage layout explicitly.
  - Every retrieval entry point (`vector_search.search`, `graph_traversal.*`,
    `cache_manager`) must take `subject_id` and be physically incapable of reading another
    subject's data.
  - Add an assertion/guard layer: a query carrying `subject_id` can never load a path or
    table belonging to a different subject.
- **Accept:** A test that issues a query for subject A and asserts no subject B file/table
  is opened passes. Storage layout documented in `docs/`.

### B2 — Pluggable generation layer (local ↔ cloud)
- **Goal:** Swap the LLM without touching retrieval.
- **Action:**
  - Introduce a single generation interface (e.g. `LLMProvider`) with `generate()` and
    `generate_stream()`.
  - Implement `OllamaProvider` (wraps current calls) and `CloudProvider` (OpenAI/Anthropic,
    bring-your-own-key from config/env).
  - Route all model calls (`router._think_aloud`, `_analyse_images`,
    `core.generation.generate_response`, `graph_maintenance.summarise_community`) through
    the provider interface.
  - Selection via config: `LLM_MODE = local | cloud`.
- **Accept:** Switching `LLM_MODE` changes the backing model with no change to retrieval
  code. Both providers satisfy the same interface.

### B3 — Incremental graph construction
- **Goal:** Stop rebuilding the whole graph on every ingest.
- **Action:**
  - Persist the per-subject graph (serialise igraph, or store nodes/edges in LanceDB/SQLite).
  - On new document ingest, extract concepts/relationships for **new chunks only** and
    merge into the existing graph (add new nodes, update edge weights/attributes).
  - Keep stable entity UUIDs across merges (already done in `graph_builder`) so identity
    is preserved.
- **Accept:** Ingesting a second document does not recompute the first document's graph;
  node UUIDs remain stable; edge weights accumulate correctly.

### B4 — Two-tier retrieval over the persistent graph
- **Goal:** Align retrieval tiers with the persistent per-subject graph + community summaries.
- **Action:**
  - **Local tier (specific questions):** vector search → entity-id bridge → graph
    neighbourhood expansion (existing MODERATE/COMPLEX paths, but reading the *persistent*
    graph from B3 rather than rebuilding from query-window chunks).
  - **Global tier (broad questions):** retrieve community summaries (produced by
    `graph_maintenance`) for high-level/thematic queries.
  - Classifier (improved, see B5) decides which tier(s) to use.
- **Accept:** Broad queries surface community summaries; specific queries surface
  graph-expanded chunks; both read from persistent per-subject structures.

### B5 — Replace brittle query classifier
- **Goal:** Remove keyword-matching fragility that mis-routes queries.
- **Action:**
  - Replace keyword lists with either (a) embedding-similarity against a small labelled
    set of example queries per complexity tier, or (b) a lightweight LLM classifier via the
    B2 provider interface.
  - Keep the existing tier enum (`SIMPLE/MODERATE/COMPLEX/IMAGE/WEB_REQUIRED`).
- **Accept:** Representative mis-classified examples (e.g. "difference between a list and a
  tuple" → should be SIMPLE/MODERATE, not COMPLEX) now route correctly in a small test set.

### B6 — Close the feedback loop (use the data already collected)
- **Goal:** Turn collected feedback into actual retrieval improvement.
- **Action:**
  - Consume `get_correction_pairs` as few-shot examples in generation for matching queries.
  - Consume `get_low_quality_chunks` to down-rank or flag-for-reindex chunks repeatedly
    marked irrelevant.
  - Document the loop in `docs/` so its effect is observable.
- **Accept:** Corrections measurably influence subsequent answers to similar queries;
  repeatedly-irrelevant chunks are demoted.

### Target architecture (reference)

```
                 ┌──────────────────────────────────────────────┐
                 │              Chrome Extension                  │
                 └───────────────────────┬──────────────────────┘
                                         │ (cookie auth)
                 ┌───────────────────────▼──────────────────────┐
                 │   Node server (auth, ownership checks,         │
                 │   X-Internal-Token, proxy)                     │
                 └───────────────────────┬──────────────────────┘
                                         │ internal token
                 ┌───────────────────────▼──────────────────────┐
                 │              FastAPI backend                   │
                 │                                                │
                 │  Router ── classify (B5) ── tier select (B4)   │
                 │    │                                           │
                 │    ├─ Vector search ─┐                         │
                 │    ├─ Graph traversal┤ per-subject (B1)        │
                 │    ├─ Community summ.─┘ persistent graph (B3)  │
                 │    └─ Web fallback (Tavily)                    │
                 │                                                │
                 │  Generation via LLMProvider (B2: local|cloud)  │
                 │  Feedback loop (B6) ──► influences retrieval   │
                 └───────────────────────┬──────────────────────┘
                                         │
          ┌──────────────────────────────┼──────────────────────────────┐
          ▼                              ▼                               ▼
   LanceDB per subject          Persistent igraph            SQLite (users, subjects,
   (vectors + summaries)        per subject (B3)             chat, feedback)
```

### Stage B exit gate
B1–B6 complete and verified. Per-subject isolation is structurally enforced, generation is
pluggable, the graph is persistent/incremental, retrieval is two-tier, the classifier is no
longer keyword-based, and the feedback loop affects output. Produce a final report.

---

## Global acceptance summary
1. Stage A fully complete before any Stage B edit. ✅ gate required.
2. No unauthenticated access to user data or the Python service.
3. No blocking model calls on the async event loop.
4. Graph build is sub-quadratic and incremental.
5. Subject isolation is a structural guarantee with a passing test.
6. Generation model is swappable local↔cloud behind one interface.
7. Every change preserves existing behaviour unless explicitly altered.

*If any instruction conflicts with observed code reality, stop and report the conflict
rather than guessing.*
