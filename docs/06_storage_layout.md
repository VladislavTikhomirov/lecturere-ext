# Storage layout — per-subject isolation

A subject (= module / discipline) is the unit of data ownership for retrieval.
Two subjects belonging to different users — or even the same user — must
never see each other's documents, vectors, graph, cache, or community
summaries. This file describes how that isolation is enforced.

## On-disk layout

```
backend/
  lance_db/
    1.db/                       # LanceDB directory for subject 1
      documents.lance/          #   chunks (text, vector, concepts, ids)
      _query_cache.lance/       #   semantic answer cache (B0)
    2.db/                       # …subject 2 (totally disjoint)
    …
  graphs/
    1.pkl                       # persistent igraph for subject 1 (B3)
    2.pkl                       # …subject 2
    …
  uploads/                      # raw uploaded files; subject is in DB row
```

Every per-subject artefact follows the pattern `<root>/<subject_id>.<ext>`.
There is **no** path in which a subject's id appears as a filter — the id is
always part of the *path*, so a query against subject A physically cannot
read subject B's files.

## Code guards

All callers MUST construct their paths through `core.retrieval.isolation`:

- `subject_db_path(subject_id)` → LanceDB directory for that subject.
- `subject_graph_path(subject_id)` → persistent graph file for that subject.

These helpers:

1. Coerce `subject_id` to a positive integer (no path-traversal payloads).
2. `realpath()` the resulting path and assert it sits inside the expected
   root. A mismatch raises `SubjectIsolationError`.

Direct construction with `os.path.join(LANCE_DB_DIR, ...)` is forbidden in
new code; existing call sites have been migrated.

## Retrieval entry points

These functions take `subject_id` and use only that subject's resources:

- `core.retrieval.vector_search.search`
- `core.retrieval.graph_traversal.*`  *(operates on graphs already filtered by subject)*
- `infrastructure.cache_manager.CacheManager(subject_id)`
- `infrastructure.persistent_graph.load_subject_graph / save_subject_graph`
- `infrastructure.graph_maintenance.run_maintenance`

The Node proxy additionally enforces that the authenticated user owns
`subject_id` *before* the request ever reaches Python; the FastAPI middleware
verifies the shared internal token. Together this is defence in depth:

```
user JWT → Node ownership check → internal token → FastAPI → isolation guard
```

## Test

`backend/tests/test_isolation.py` issues a query for subject A and snapshots
every path passed to `lancedb.connect`. It asserts no path containing
`{subject_b}.db` is ever opened, and verifies `subject_db_path` rejects
escape attempts (`..`, negatives, non-integers).
