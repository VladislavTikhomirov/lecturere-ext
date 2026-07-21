# Eval harness

Permanent regression protection for the retrieval pipeline (Stage C / C1).

## What it does

For each curated example (`query`, `subject_id`, `expected_sources`,
`expected_answer`, optional `expected_tier`):

1. Calls the **live** in-process pipeline (`core.retrieval.router.route_query`).
2. Snapshots the chunks the pipeline actually retrieved (we spy on
   `vector_search.search`, not the post-graph-expansion set, so the score
   reflects retrieval not post-processing).
3. Extracts the chosen complexity tier from the `STATUS:` line the router
   emits.
4. Scores:
   - **source_recall** — fraction of expected sources that appeared.
   - **answer_similarity** — cosine of embedded actual vs expected answer
     (sentence-transformers, all-MiniLM-L6-v2).
   - **tier_match** — exact match against `expected_tier` (skipped if not set).

If any example falls below the thresholds (`--min-source-recall`,
`--min-answer-similarity`) or the tier mismatches, that example is flagged
as a regression and the process exits non-zero.

## Usage

```bash
# from backend/
python -m tools.eval_runner --dataset example_cs --subject-override 7
python -m tools.eval_runner --dataset example_cs --json > report.json
```

`--dataset` resolves to `tools/eval_runner/datasets/<name>.yaml` or a literal
path. `--subject-override` is useful when the dataset was authored against a
different SQLite database than the one you're running locally.

## Honest caveats

This harness encodes **your** assumptions about a good answer. A green run
means "consistent with my expectations" — not "users find this useful."

It is regression protection. It does not replace a real user, an open-ended
review, or an A/B test against humans. Don't use a passing eval to argue
that a change "improves quality"; use it to argue that a change "didn't
silently break the cases I already trust."

The thresholds (default `recall=0.50`, `similarity=0.45`) are deliberately
permissive. If you tighten them, do it *only* after stabilising your dataset
on a model and `LLM_MODE` you're satisfied with; otherwise you'll be chasing
noise.

## Comparing local vs cloud (D5)

After Stage D, run the dataset through **both** pipelines and surface any
regression of cloud vs local:

```bash
python -m tools.eval_runner.compare --dataset example_cs --subject-override 7
```

`--regression-tolerance` (default `-0.10`) controls how far each per-example
metric is allowed to drop before it's flagged. Tier changes are always
flagged. Non-zero exit on any regression.

## CI gate

Wire as a job that runs `python -m tools.eval_runner --dataset <name>` on
each PR. Non-zero exit = block the merge. Recommended split: one job per
discipline so failures localise.
