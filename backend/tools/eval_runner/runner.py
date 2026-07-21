"""Live-pipeline eval runner.

Loads a YAML dataset, runs each example through the in-process pipeline
(``core.retrieval.router.route_query``), captures retrieved chunks + the
streamed answer, and scores against the expected fields.

This is the *measurement layer* described in AGENT_SPEC_2.md C1. It does NOT
validate that users find answers useful; it only protects against silent
regressions in retrieval / generation as the code evolves.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import re
import sys
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Make ``backend/`` importable when invoked as ``python -m tools.eval_runner``.
_HERE = Path(__file__).resolve()
_BACKEND = _HERE.parents[2]
sys.path.insert(0, str(_BACKEND))

from core.retrieval import vector_search  # noqa: E402
from core.retrieval.classifier import classify as classify_query  # noqa: E402
from . import scorer  # noqa: E402

logger = logging.getLogger("eval_runner")

# Default thresholds. Below these an example is counted as a regression.
DEFAULT_SOURCE_RECALL = 0.5
DEFAULT_ANSWER_SIMILARITY = 0.45


@dataclass
class ExampleResult:
    name: str
    query: str
    subject_id: int
    actual_answer: str
    retrieved_sources: List[str]
    actual_tier: Optional[str]
    source_recall: float
    answer_similarity: float
    tier_match: Optional[bool]
    duration_seconds: float
    passed: bool
    failures: List[str] = field(default_factory=list)


@dataclass
class Report:
    dataset: str
    llm_mode: str
    total: int
    passed: int
    failed: int
    examples: List[ExampleResult]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "dataset": self.dataset,
            "llm_mode": self.llm_mode,
            "total": self.total,
            "passed": self.passed,
            "failed": self.failed,
            "examples": [asdict(e) for e in self.examples],
        }


# ---------------------------------------------------------------------------
# Dataset loading
# ---------------------------------------------------------------------------


def load_dataset(path: Path) -> List[Dict[str, Any]]:
    raw = path.read_text()
    try:
        import yaml  # type: ignore

        data = yaml.safe_load(raw)
    except ImportError:
        # Fallback: try JSON-ish parsing if PyYAML isn't installed.
        data = json.loads(raw)
    if not isinstance(data, list):
        raise ValueError(f"Dataset {path} must be a top-level YAML/JSON list")
    return data


# ---------------------------------------------------------------------------
# Pipeline shim
# ---------------------------------------------------------------------------

_STATUS_PREFIX = "STATUS:"
_TIER_RE = re.compile(r"classified as ([A-Z_]+)")


async def _run_one(
    query: str,
    subject_id: int,
    subject_name: Optional[str],
) -> Tuple[str, List[str], Optional[str]]:
    """Run the live pipeline and split (answer, retrieved_sources, tier)."""
    # Snapshot retrieved chunks by patching vector_search.search so we capture
    # what the pipeline actually saw (graph expansion can drop or add chunks).
    captured_sources: List[str] = []
    original_search = vector_search.search

    def _spy(*args, **kwargs):
        results = original_search(*args, **kwargs)
        for r in results:
            src = r.get("source")
            if src and src not in captured_sources:
                captured_sources.append(src)
        return results

    vector_search.search = _spy  # type: ignore[assignment]
    try:
        from core.retrieval.router import route_query

        answer_parts: List[str] = []
        tier: Optional[str] = None
        async for chunk in route_query(
            query, subject_id, subject_name=subject_name, enable_cache=False
        ):
            if chunk.startswith(_STATUS_PREFIX):
                m = _TIER_RE.search(chunk)
                if m:
                    tier = m.group(1)
                continue
            answer_parts.append(chunk)
        return "".join(answer_parts), captured_sources, tier
    finally:
        vector_search.search = original_search  # type: ignore[assignment]


def _evaluate_example(
    example: Dict[str, Any],
    actual_answer: str,
    retrieved_sources: List[str],
    actual_tier: Optional[str],
    duration: float,
    min_recall: float,
    min_similarity: float,
) -> ExampleResult:
    expected_sources = example.get("expected_sources", []) or []
    expected_answer = example.get("expected_answer", "")
    expected_tier = example.get("expected_tier")

    recall = scorer.source_recall(retrieved_sources, expected_sources)
    sim = scorer.answer_similarity(actual_answer, expected_answer)
    tm = scorer.tier_match(actual_tier, expected_tier)

    failures: List[str] = []
    if expected_sources and recall < min_recall:
        failures.append(f"source_recall {recall:.2f} < {min_recall:.2f}")
    if expected_answer and sim < min_similarity:
        failures.append(f"answer_similarity {sim:.2f} < {min_similarity:.2f}")
    if tm is False:
        failures.append(f"tier {actual_tier} != {expected_tier}")

    return ExampleResult(
        name=example.get("name", example.get("query", "")[:40]),
        query=example["query"],
        subject_id=int(example["subject_id"]),
        actual_answer=actual_answer,
        retrieved_sources=retrieved_sources,
        actual_tier=actual_tier,
        source_recall=recall,
        answer_similarity=sim,
        tier_match=tm,
        duration_seconds=duration,
        passed=not failures,
        failures=failures,
    )


async def run_dataset(
    dataset_path: Path,
    *,
    min_recall: float = DEFAULT_SOURCE_RECALL,
    min_similarity: float = DEFAULT_ANSWER_SIMILARITY,
    subject_override: Optional[int] = None,
) -> Report:
    examples = load_dataset(dataset_path)
    results: List[ExampleResult] = []
    llm_mode = os.environ.get("LLM_MODE", "local")

    for ex in examples:
        if subject_override is not None:
            ex = {**ex, "subject_id": subject_override}
        if "query" not in ex or "subject_id" not in ex:
            logger.warning("Skipping invalid example: %s", ex)
            continue
        t0 = time.monotonic()
        try:
            answer, sources, tier = await _run_one(
                ex["query"], int(ex["subject_id"]), ex.get("subject_name")
            )
        except Exception as exc:
            logger.exception("Example crashed: %s", ex.get("name", ex["query"]))
            results.append(ExampleResult(
                name=ex.get("name", ex["query"][:40]),
                query=ex["query"],
                subject_id=int(ex["subject_id"]),
                actual_answer="",
                retrieved_sources=[],
                actual_tier=None,
                source_recall=0.0,
                answer_similarity=0.0,
                tier_match=False if ex.get("expected_tier") else None,
                duration_seconds=time.monotonic() - t0,
                passed=False,
                failures=[f"pipeline error: {exc}"],
            ))
            continue
        results.append(
            _evaluate_example(
                ex, answer, sources, tier,
                time.monotonic() - t0, min_recall, min_similarity,
            )
        )

    passed = sum(1 for r in results if r.passed)
    return Report(
        dataset=str(dataset_path),
        llm_mode=llm_mode,
        total=len(results),
        passed=passed,
        failed=len(results) - passed,
        examples=results,
    )


# ---------------------------------------------------------------------------
# CLI / pretty-printing
# ---------------------------------------------------------------------------


def _print_report(report: Report) -> None:
    print()
    print(f"Eval report — {report.dataset}")
    print(f"LLM_MODE: {report.llm_mode}")
    print(f"Examples: {report.total} | Passed: {report.passed} | Failed: {report.failed}")
    print("-" * 72)
    for ex in report.examples:
        flag = "PASS" if ex.passed else "FAIL"
        print(
            f"[{flag}] {ex.name:<40} "
            f"recall={ex.source_recall:.2f} sim={ex.answer_similarity:.2f} "
            f"tier={ex.actual_tier or '-'} "
            f"({ex.duration_seconds:.1f}s)"
        )
        for reason in ex.failures:
            print(f"        ↳ {reason}")
    print("-" * 72)
    if report.failed:
        print(f"REGRESSION — {report.failed} example(s) failed")
    else:
        print("OK — no regressions detected")


def _resolve_dataset(name_or_path: str) -> Path:
    p = Path(name_or_path)
    if p.exists():
        return p
    # Look in tools/eval_runner/datasets/<name>.yaml
    candidate = _HERE.parent / "datasets" / f"{name_or_path}.yaml"
    if candidate.exists():
        return candidate
    raise SystemExit(f"Dataset not found: {name_or_path}")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the eval harness against the live retrieval pipeline.",
    )
    parser.add_argument("--dataset", required=True, help="dataset name (under datasets/) or path")
    parser.add_argument(
        "--subject-override", type=int, default=None,
        help="map every dataset example onto this subject id (useful when "
             "your local DB doesn't share ids with the curated set)",
    )
    parser.add_argument(
        "--min-source-recall", type=float, default=DEFAULT_SOURCE_RECALL,
    )
    parser.add_argument(
        "--min-answer-similarity", type=float, default=DEFAULT_ANSWER_SIMILARITY,
    )
    parser.add_argument(
        "--json", action="store_true", help="emit the full report as JSON to stdout",
    )
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO)

    dataset_path = _resolve_dataset(args.dataset)
    report = asyncio.run(
        run_dataset(
            dataset_path,
            min_recall=args.min_source_recall,
            min_similarity=args.min_answer_similarity,
            subject_override=args.subject_override,
        )
    )

    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        _print_report(report)

    return 0 if report.failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
