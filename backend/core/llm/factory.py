"""Factory selecting an :class:`LLMProvider` based on env config."""
from __future__ import annotations

import logging
import os
from typing import Optional

from .base import LLMProvider, Purpose

logger = logging.getLogger(__name__)


def _mode() -> str:
    return os.environ.get("LLM_MODE", "local").lower()


def _model_override(purpose: Purpose) -> Optional[str]:
    """Allow per-purpose model overrides via env (e.g. LLM_MODEL_GENERATION)."""
    return os.environ.get(f"LLM_MODEL_{purpose.name}") or os.environ.get("LLM_MODEL")


def get_provider(purpose: Purpose) -> LLMProvider:
    """Construct a provider for ``purpose`` honouring ``LLM_MODE``."""
    mode = _mode()
    model = _model_override(purpose)

    if mode == "cloud":
        from .cloud_provider import CloudProvider

        return CloudProvider(purpose, model=model)

    if mode != "local":
        logger.warning("Unknown LLM_MODE=%s, defaulting to local", mode)

    from .ollama_provider import OllamaProvider

    return OllamaProvider(purpose, model=model)
