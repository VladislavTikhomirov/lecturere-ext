"""Side-by-side eval: run a dataset in BOTH local and cloud modes and flag
regressions of cloud vs local (D5).

The local pipeline is treated as the *reference* — cloud is the new system
under test. Per example we compute three deltas:

  - recall_delta       = cloud.source_recall      - local.source_recall
  - similarity_delta   = cloud.answer_similarity  - local.answer_similarity
  - tier_changed       = cloud.tier               != local.tier

An example is flagged as a regression if either delta falls below
``--regression-tolerance`` (default -0.10), or the tier changed. The
process exits non-zero if any example regresses.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Dict, List, Tuple

_HERE = Path(__file__).resolve()
_BACKEND = _HERE.parents[2]
sys.path.insert(0, str(_BACKEND))

from .runner import (  # noqa: E402
    DEFAULT_ANSWER_SIMILARITY, DEFAULT_SOURCE_RECALL, Report,
    _resolve_dataset, run_dataset,
)

logger = logging.getLogger("eval_compare")


async def _run_mode(
    dataset_path: Path,
    mode: str,
    *,
    min_recall: float,
    min_similarity: float,
    subject_override: int = None,
) -> Report:
    os.environ["LLM_MODE"] = mode
    return await run_dataset(
        dataset_path,
        min_recall=min_recall,
        min_similarity=min_similarity,
        subject_override=subject_override,
    )


def _diff_reports(local: Report, cloud: Report, tolerance: float) -> Tuple[List[Dict], int]:
    by_name_local = {e.name: e for e in local.examples}
    by_name_cloud = {e.name: e for e in cloud.examples}
    diffs: List[Dict] = []
    regressions = 0
    for name in by_name_local:
        if name not in by_name_cloud:
            continue
        l, c = by_name_local[name], by_name_cloud[name]
        recall_delta = c.source_recall - l.source_recall
        sim_delta = c.answer_similarity - l.answer_similarity
        tier_changed = (l.actual_tier or "") != (c.actual_tier or "")
        regressed_reasons: List[str] = []
        if recall_delta < tolerance:
            regressed_reasons.append(
                f"source_recall {l.source_recall:.2f}->{c.source_recall:.2f}"
            )
        if sim_delta < tolerance:
            regressed_reasons.append(
                f"answer_similarity {l.answer_similarity:.2f}->{c.answer_similarity:.2f}"
            )
        if tier_changed:
            regressed_reasons.append(
                f"tier {l.actual_tier}->{c.actual_tier}"
            )
        if regressed_reasons:
            regressions += 1
        diffs.append({
            "name": name,
            "local_recall": l.source_recall,
            "cloud_recall": c.source_recall,
            "recall_delta": round(recall_delta, 3),
            "local_similarity": l.answer_similarity,
            "cloud_similarity": c.answer_similarity,
            "similarity_delta": round(sim_delta, 3),
            "local_tier": l.actual_tier,
            "cloud_tier": c.actual_tier,
            "tier_changed": tier_changed,
            "regressed": bool(regressed_reasons),
            "reasons": regressed_reasons,
        })
    return diffs, regressions


def _print_diff(diffs: List[Dict], regressions: int) -> None:
    print()
    print("Cloud vs Local — eval delta")
    print("-" * 86)
    print(f"{'example':<32} {'recall Δ':>10} {'sim Δ':>10} {'tier (L→C)':>22} flag")
    print("-" * 86)
    for d in diffs:
        flag = " REG" if d["regressed"] else ""
        tier = f"{d['local_tier'] or '-'} → {d['cloud_tier'] or '-'}"
        print(
            f"{d['name'][:32]:<32} {d['recall_delta']:>+10.3f} "
            f"{d['similarity_delta']:>+10.3f} {tier:>22}{flag}"
        )
        for r in d["reasons"]:
            print(f"  ↳ {r}")
    print("-" * 86)
    if regressions:
        print(f"REGRESSION — {regressions} example(s) materially regressed in cloud mode")
    else:
        print("OK — cloud is within tolerance of local on every example")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the eval dataset in LOCAL and CLOUD modes; "
                    "fail on any material cloud-vs-local regression.",
    )
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--subject-override", type=int, default=None)
    parser.add_argument(
        "--min-source-recall", type=float, default=DEFAULT_SOURCE_RECALL,
    )
    parser.add_argument(
        "--min-answer-similarity", type=float, default=DEFAULT_ANSWER_SIMILARITY,
    )
    parser.add_argument(
        "--regression-tolerance", type=float, default=-0.10,
        help="Any per-example metric drop more negative than this counts "
             "as a regression. Default -0.10.",
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO)
    dataset_path = _resolve_dataset(args.dataset)

    # Snapshot LLM_MODE so we can restore it after.
    original_mode = os.environ.get("LLM_MODE")
    try:
        local_report = asyncio.run(_run_mode(
            dataset_path, "local",
            min_recall=args.min_source_recall,
            min_similarity=args.min_answer_similarity,
            subject_override=args.subject_override,
        ))
        cloud_report = asyncio.run(_run_mode(
            dataset_path, "cloud",
            min_recall=args.min_source_recall,
            min_similarity=args.min_answer_similarity,
            subject_override=args.subject_override,
        ))
    finally:
        if original_mode is None:
            os.environ.pop("LLM_MODE", None)
        else:
            os.environ["LLM_MODE"] = original_mode

    diffs, regressions = _diff_reports(
        local_report, cloud_report, args.regression_tolerance,
    )

    if args.json:
        print(json.dumps({
            "local": local_report.to_dict(),
            "cloud": cloud_report.to_dict(),
            "diffs": diffs,
            "regressions": regressions,
        }, indent=2))
    else:
        _print_diff(diffs, regressions)

    return 0 if regressions == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
