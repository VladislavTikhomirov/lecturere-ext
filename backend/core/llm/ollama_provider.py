"""Ollama-backed implementation of :class:`LLMProvider`."""
from __future__ import annotations

import logging
from typing import Iterator, List, Optional

import ollama

from .base import LLMProvider, ProviderError, Purpose

logger = logging.getLogger(__name__)


# Per-purpose default models. Override via the LLM_MODEL_<PURPOSE> env vars
# in :mod:`core.llm.factory`.
_DEFAULT_MODELS = {
    Purpose.GENERATION: "gemma3:12b",
    Purpose.THINKING: "gemma3:4b",
    Purpose.VISION: "gemma3:4b",
    Purpose.SUMMARY: "gemma:2b",
    Purpose.QUERY_EXPANSION: "gemma2:2b",
    Purpose.SYNTHESIS: "llama3.1:8b",
    Purpose.CLASSIFIER: "gemma:2b",
    Purpose.EXTRACTION: "gemma:2b",
}


class OllamaProvider(LLMProvider):
    def __init__(self, purpose: Purpose, model: Optional[str] = None):
        self.purpose = purpose
        self.model = model or _DEFAULT_MODELS[purpose]

    def _options(
        self, timeout: Optional[float], max_tokens: Optional[int]
    ) -> dict:
        opts = {}
        if timeout is not None:
            opts["timeout"] = timeout
        if max_tokens is not None:
            # Ollama's option name for the output cap.
            opts["num_predict"] = int(max_tokens)
        return opts

    def generate(
        self,
        prompt: str,
        *,
        json_mode: bool = False,
        images: Optional[List[str]] = None,
        timeout: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        kwargs = {"model": self.model, "prompt": prompt, "stream": False}
        if images:
            kwargs["images"] = images
        if json_mode:
            kwargs["format"] = "json"
        opts = self._options(timeout, max_tokens)
        if opts:
            kwargs["options"] = opts
        try:
            response = ollama.generate(**kwargs)
            return response.get("response", "")
        except Exception as exc:  # noqa: BLE001
            logger.warning("ollama.generate failed (%s): %s", self.model, exc)
            raise ProviderError(str(exc)) from exc

    def generate_stream(
        self,
        prompt: str,
        *,
        images: Optional[List[str]] = None,
        timeout: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> Iterator[str]:
        kwargs = {"model": self.model, "prompt": prompt, "stream": True}
        if images:
            kwargs["images"] = images
        opts = self._options(timeout, max_tokens)
        if opts:
            kwargs["options"] = opts
        try:
            for chunk in ollama.generate(**kwargs):
                piece = chunk.get("response", "")
                if piece:
                    yield piece
        except Exception as exc:  # noqa: BLE001
            logger.warning("ollama.generate_stream failed (%s): %s", self.model, exc)
            raise ProviderError(str(exc)) from exc
