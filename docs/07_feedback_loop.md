# Feedback loop (B6)

Explicit ratings, comments, and corrections submitted via the chat UI are
persisted in SQLite by `infrastructure.feedback_loop`. The retrieval pipeline
*reads* this table on every query so feedback measurably influences answers.

## Data shape

Two tables:

- `query_feedback(id, subject_id, query_text, response_text, rating, comment,
  correction, feedback_type, created_at)`
- `retrieval_metrics(id, feedback_id, chunk_source, chunk_text, was_relevant,
  created_at)` — labelled by the user thumbs-up/down per surfaced chunk.

Both have `PRAGMA foreign_keys = ON` enforced on every connect.
`query_feedback.subject_id` is indexed (`idx_feedback_subject`).

## Closed loop — what flows back into retrieval

For every query the router does **two** feedback-driven reads:

1. **Correction pairs** — `get_correction_pairs(subject_id)` returns
   `(query_text, response_text, correction)` rows where the user supplied a
   manual correction. The router embeds the current query, embeds each
   stored `query_text`, picks the top-3 most similar, and hands them to
   `core.generation.generate_response` as few-shot examples. The model is
   instructed to mirror the user-approved style and accuracy.

2. **Low-quality chunk sources** — `get_low_quality_chunks(subject_id)`
   returns sources marked irrelevant in more than half of their retrievals.
   The router passes that list to `vector_search.search`, which filters
   those chunks out of the candidate set before any graph expansion.

## End-to-end path

```
user thumbs-down chunk      ──►  retrieval_metrics row
user types a correction     ──►  query_feedback.correction
              │
              │  (next query for same subject)
              ▼
router.route_query
   ├─ get_correction_pairs(subject_id)  ──►  top-3 by embedding similarity
   │                                          ──►  few-shot examples in prompt
   └─ get_low_quality_chunks(subject_id) ──►  filter applied to vector_search
                                              ──►  chunks demoted out of context
```

## Observability

- `Router: demoting N low-quality source(s) flagged by feedback` is logged
  whenever the filter activates.
- The summary endpoint `GET /api/v1/subjects/{id}/feedback` exposes the
  current numbers (average rating, distribution, recent low-rated queries).

## Verifying the effect

To confirm the loop is closed, ask the same question twice:

1. First call: note the answer; thumbs-down two of the cited chunks and
   submit a `correction`.
2. Second call: the previously-cited bad sources should be absent from the
   selected chunks; the answer should reflect the corrected version's
   wording.

Look for the `Router: demoting …` log line and the `correction_section`
appearing in the constructed prompt (logged at DEBUG level).
