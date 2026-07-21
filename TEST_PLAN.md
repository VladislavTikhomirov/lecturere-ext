# Test Plan

A working checklist of things to actually try. Tick them as you go. The
goal is to surface what's broken, not to prove what works — so if
something passes, move on; if it fails, capture what you saw and where.

Symbols:
- `[ ]` not yet attempted
- `[~]` attempted, partially working / known issue
- `[x]` confirmed working

---

## 0. Boot sanity (≈ 5 min)

Before anything else, can both servers start clean?

- [ ] **Node boots without `INTERNAL_API_TOKEN`** → throws "INTERNAL_API_TOKEN environment variable is required" (A6).
- [ ] **Node boots without `JWT_SECRET`** → throws (A6).
- [ ] **FastAPI boots without `INTERNAL_API_TOKEN`** → lifespan raises (A6).
- [ ] **Both boot with `backend/.env` + `website/.env` populated** — Node logs `Server listening at http://localhost:3000`, uvicorn logs no deprecation warning about `@app.on_event` (A8).
- [ ] **`GET http://localhost:8000/`** returns `{"message": "Lecturer backend is running"}`.
- [ ] **`GET http://localhost:8000/api/v1/health`** returns `{"status":"ok"}`.
- [ ] **`GET http://localhost:8000/api/v1/subjects`** WITHOUT `X-Internal-Token` → **401** (A2).
- [ ] **Same with the header** → 200.

## 1. Stage A — bug fixes (≈ 15 min)

- [ ] `GET http://localhost:3000/users` → **404** (route was deleted, A1).
- [ ] `POST /api/subjects/<id-you-do-NOT-own>` with a valid login cookie → **404** (A2).
- [ ] Submit `/login` 11+ times in 15 min from one IP → **429** (A4).
- [ ] `/forgot-password` with **known** email → `{"message":"success"}`.
- [ ] `/forgot-password` with **unknown** email → same status, same body (A5).
- [ ] Upload a 100 MB `.exe` to the document endpoint → **400** (A7).
- [ ] Upload a 1 MB `.pdf` → 200, ingestion starts.
- [ ] Tail `backend.log` during ingestion — confirm `logger.info` lines, **no `print(`** output (A13).
- [ ] `git ls-files | grep DS_Store` → empty (A13).

## 2. Stage B — Graph RAG architecture (≈ 20 min)

### Per-subject isolation
- [ ] `cd backend && pytest tests/test_isolation.py` → all 11 pass.
- [ ] Open `backend/lance_db/` after ingesting into subject 7 → there is a `7.db/` directory and **no other** new directories.
- [ ] Open `backend/graphs/` after the same ingest → `7.pkl` + `7.pkl.entities.json` exist.

### Incremental persistent graph (B3)
- [ ] Ingest doc A into a fresh subject. Note `<n>` chunks reported.
- [ ] Ingest doc B into the same subject. Logs should say `Persistent graph now: X entities, Y edges.` where X >> doc-A-only count.
- [ ] Open `backend/graphs/<sid>.pkl.entities.json` — entities that appeared in both docs share the **same UUID** across runs.

### Classifier (B5)
- [ ] Ask "what is a hash table" → STATUS line shows `classified as SIMPLE`.
- [ ] Ask "compare CNNs and RNNs for sequence modelling" → `COMPLEX`.
- [ ] Ask "difference between a list and a tuple" → **SIMPLE** (this was the canonical pre-B5 miss).

### Feedback loop (B6)
- [ ] Submit feedback with `rating=4`, `correction="<your alternative>"` on a query Q1.
- [ ] Ask a near-duplicate of Q1 immediately after. The prompt sent to the LLM should include the correction as a few-shot example. Confirm by tailing logs at DEBUG level.
- [ ] Submit `was_relevant=0` on a chunk source S three+ times.
- [ ] Ask a query that would otherwise retrieve S → log line `demoting N low-quality source(s)` appears; S not in retrieved set.

## 3. Stage C — Tooling (≈ 30 min)

### Smoke test
- [ ] `cd backend && python -m tools.smoke_test`
  - [ ] Ollama running? If not, expected fail.
  - [ ] Outputs `[1/3] ingesting`, `[2/3] running canned queries`, `[3/3] cleanup`.
  - [ ] Exit 0 on healthy build.
  - [ ] Intentionally rename `core/retrieval/router.py` to break import → exit ≠ 0, clear error.

### Eval harness
- [ ] `python -m tools.eval_runner --dataset example_cs --subject-override <real-id>` runs end-to-end.
- [ ] Curate a real dataset (`backend/tools/eval_runner/datasets/<your_subject>.yaml`):
  - [ ] At least 10 examples.
  - [ ] Mix of SIMPLE / MODERATE / COMPLEX `expected_tier` values.
  - [ ] `expected_sources` exactly matches a filename in your `documents` table.
- [ ] Run it. Capture the baseline numbers — this is your reference for future PRs.
- [ ] Break retrieval deliberately (rename a source file) → eval exits non-zero with sensible failure reasons.

### Reindex CLI
- [ ] `python -m tools.reindex --subject <id> --dry-run` lists all docs without touching disk.
- [ ] `python -m tools.reindex --subject <id>` rebuilds. Verify:
  - [ ] `backend/lance_db/<id>.db` recreated.
  - [ ] `backend/graphs/<id>.pkl` recreated.
  - [ ] Community summaries refreshed (`run_maintenance_async` log line at the end).
- [ ] Re-run an eval query and confirm same retrieval quality post-reindex.

### Cost guard
- [ ] Set `MAX_INPUT_TOKENS=200` in `backend/.env`.
- [ ] Ask a normal query in cloud mode → STATUS line `Cost guard kept N chunks (dropped M …)` appears.
- [ ] Set `MAX_INPUT_TOKENS=20` → STATUS line `Query refused — prompt exceeds the configured input-token budget.` appears, **no cloud call fired**.
- [ ] Restore `MAX_INPUT_TOKENS=8000`.

## 4. Stage D — Local / Cloud split (≈ 30 min)

### Local pipeline (`LLM_MODE=local`, default)
- [ ] Ask a text query → STATUS lines include `Thinking through the question...` and follow-up reasoning bullets (separate Ollama call, this is the UX feature).
- [ ] Ask an image query (attach a photo) → exactly **one** vision call (verify by Ollama logs); no think-aloud STATUS lines.
- [ ] Pipeline timeout fires after 180 s when Ollama is hung (kill the daemon mid-query) → STATUS `Pipeline timed out`.

### Cloud pipeline (`LLM_MODE=cloud`)
- [ ] `pip install anthropic` in venv.
- [ ] Set `ANTHROPIC_API_KEY=...` in `backend/.env`, restart uvicorn.
- [ ] Ask one cheap text query. Watch Anthropic console:
  - [ ] Exactly **1** message call.
  - [ ] Input tokens ≤ `MAX_INPUT_TOKENS`.
  - [ ] Output capped at `MAX_OUTPUT_TOKENS`.
- [ ] STATUS line `Reasoning:` appears followed by bulleted reasoning, then the streamed answer — all in the same single call.
- [ ] Set `CLOUD_SHOW_REASONING=0`, restart, repeat → no `Reasoning:` STATUS, no `<reasoning>` block in output.
- [ ] Image query → exactly **1** vision call.

### Comparison
- [ ] `python -m tools.eval_runner.compare --dataset <yours> --subject-override <id>` runs both modes back-to-back.
- [ ] Look at the deltas. Cloud should be within `±0.10` of local on recall and similarity for most examples.
- [ ] If cloud regresses on one example, read the cloud response; usually the cost guard dropped the relevant chunk.

## 5. End-to-end user flows (≈ 30 min)

These are the journeys a real student will take. Walk each one.

### Registration → login → first query
- [ ] Sign up with a fresh email.
- [ ] Receive verification email, confirm.
- [ ] Log in.
- [ ] Create a subject ("Biology").
- [ ] Upload one PDF.
- [ ] Watch the ingestion log finish.
- [ ] Ask a question grounded in the PDF.
- [ ] Answer cites the PDF in context, streams progressively, finishes.
- [ ] Refresh the page — conversation persists.

### Multi-subject isolation (the spec's structural guarantee)
- [ ] Create subjects A and B. Upload doc into A only.
- [ ] Ask the same question in A and B.
- [ ] A returns a grounded answer; B falls back to web (Tavily) — no cross-contamination.

### Feedback round trip
- [ ] Thumbs-down a chunk on a flaky answer.
- [ ] Submit a correction.
- [ ] Ask the same question again.
- [ ] Answer reflects the correction; the bad chunk is gone.
- [ ] Visit `/admin` → see updated rating distribution + low-rated queries.

### Account management
- [ ] Change name → persisted, reflected on refresh.
- [ ] Change email → verification code sent to new address; switch only after entering it.
- [ ] Change password → next login works only with the new one.
- [ ] Log out → cookie cleared, `/account` redirects.

### Failure modes
- [ ] Stop the FastAPI server. Ask a query in the UI → graceful error, not a crash.
- [ ] Restart it. Same query works.
- [ ] Stop Ollama. Local query → graceful timeout, no hang.
- [ ] Delete the LanceDB dir for a subject mid-session → next query falls back to web, doesn't 500.

## 6. Chrome extension (canvas-crawler) — UNTOUCHED SO FAR

You have not exercised the extension at all during the recent backend work.
Walk these before any user touches it:

- [ ] Load `canvas-crawler/` as an unpacked extension in Chrome.
- [ ] Visit a Canvas-style page; trigger whatever the extension does.
- [ ] Confirm cookie auth flows from the extension to the Node server (it
      must hit `/api/...` with the same `auth_token` cookie).
- [ ] Confirm subject ownership middleware applies to extension calls,
      not just the website.
- [ ] If the extension has any UI for chat → does the streaming arrive
      smoothly? STATUS lines render?

## 7. Production-readiness gaps (track but don't fix yet)

Don't expect these to pass — just note where they bite.

- [ ] HTTPS / TLS termination story.
- [ ] Secrets in a real vault rather than `.env` files.
- [ ] SQLite WAL mode if you expect concurrent writes.
- [ ] LanceDB on shared storage if you want >1 backend node.
- [ ] Backup / restore procedure for `website/db.sqlite` + `backend/lance_db/` +
      `backend/graphs/`.
- [ ] Per-user rate limiting on `/api/...` (only auth routes are limited).
- [ ] Anthropic key rotation procedure.
- [ ] OTLP collector wired for the existing OpenTelemetry instrumentation.

## 8. After you've gone through all of the above

- [ ] Update this file with what actually broke vs what worked.
- [ ] File the top three real bugs you found as issues / TODOs.
- [ ] Decide what gets fixed before the first real user vs. what
      ships behind a feature flag.

---

**Don't aim to clear this list in one session.** Sections 0–2 in an
afternoon, 3–4 in another, 5–6 over a weekend. If something is broken,
stop and fix it before moving on — checking boxes on a broken system
is worse than not checking them.
