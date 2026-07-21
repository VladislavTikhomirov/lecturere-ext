"""Pipeline selection — local (multi-call) vs cloud (single-call)."""
from __future__ import annotations

import logging
import os

from .base import QueryPipeline
from .cloud import CloudPipeline
from .local import LocalPipeline

logger = logging.getLogger(__name__)


def get_pipeline() -> QueryPipeline:
    """Return the pipeline matching ``LLM_MODE``."""
    mode = os.environ.get("LLM_MODE", "local").lower()
    if mode == "cloud":
        return CloudPipeline()
    if mode != "local":
        logger.warning("Unknown LLM_MODE=%s, defaulting to local pipeline", mode)
    return LocalPipeline()


__all__ = ["QueryPipeline", "LocalPipeline", "CloudPipeline", "get_pipeline"]
