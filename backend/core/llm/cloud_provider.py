"""Cloud-backed LLM provider (Anthropic Messages API).

Reads ``ANTHROPIC_API_KEY`` from the environment. Image inputs are supported.
JSON-mode is best-effort — Anthropic does not have a strict JSON-only flag, so
we prepend an instruction and rely on the caller to ``json.loads`` the result.
"""
from __future__ import annotations

import base64
import logging
import os
from typing import Iterator, List, Optional

from .base import LLMProvider, ProviderError, Purpose

logger = logging.getLogger(__name__)


_DEFAULT_MODELS = {
    Purpose.GENERATION: "claude-sonnet-4-6",
    Purpose.THINKING: "claude-haiku-4-5-20251001",
    Purpose.VISION: "claude-sonnet-4-6",
    Purpose.SUMMARY: "claude-haiku-4-5-20251001",
    Purpose.QUERY_EXPANSION: "claude-haiku-4-5-20251001",
    Purpose.SYNTHESIS: "claude-sonnet-4-6",
    Purpose.CLASSIFIER: "claude-haiku-4-5-20251001",
    Purpose.EXTRACTION: "claude-haiku-4-5-20251001",
}


def _image_block(b64: str) -> dict:
    return {
        "type": "image",
        "source": {"type": "base64", "media_type": "image/png", "data": b64},
    }


class CloudProvider(LLMProvider):
    def __init__(self, purpose: Purpose, model: Optional[str] = None):
        try:
            import anthropic  # noqa: F401
        except ImportError as exc:
            raise ProviderError(
                "anthropic SDK not installed — `pip install anthropic`"
            ) from exc
        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise ProviderError("ANTHROPIC_API_KEY is not set")
        from anthropic import Anthropic

        self.purpose = purpose
        self.model = model or _DEFAULT_MODELS[purpose]
        self._client = Anthropic(api_key=api_key)
        self._max_tokens = int(os.environ.get("LLM_MAX_TOKENS", "2048"))

    def _content(self, prompt: str, images: Optional[List[str]]) -> list:
        content: list = []
        if images:
            for img in images:
                content.append(_image_block(img))
        content.append({"type": "text", "text": prompt})
        return content

    def _resolved_max_tokens(self, max_tokens: Optional[int]) -> int:
        return int(max_tokens) if max_tokens is not None else self._max_tokens

    def generate(
        self,
        prompt: str,
        *,
        json_mode: bool = False,
        images: Optional[List[str]] = None,
        timeout: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        final_prompt = (
            "Respond ONLY with a single valid JSON object. No prose.\n\n" + prompt
            if json_mode
            else prompt
        )
        try:
            resp = self._client.messages.create(
                model=self.model,
                max_tokens=self._resolved_max_tokens(max_tokens),
                messages=[{"role": "user", "content": self._content(final_prompt, images)}],
                timeout=timeout,
            )
            parts = [b.text for b in resp.content if getattr(b, "type", "") == "text"]
            return "".join(parts)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Anthropic generate failed (%s): %s", self.model, exc)
            raise ProviderError(str(exc)) from exc

    def generate_stream(
        self,
        prompt: str,
        *,
        images: Optional[List[str]] = None,
        timeout: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> Iterator[str]:
        try:
            with self._client.messages.stream(
                model=self.model,
                max_tokens=self._resolved_max_tokens(max_tokens),
                messages=[{"role": "user", "content": self._content(prompt, images)}],
                timeout=timeout,
            ) as stream:
                for text in stream.text_stream:
                    if text:
                        yield text
        except Exception as exc:  # noqa: BLE001
            logger.warning("Anthropic stream failed (%s): %s", self.model, exc)
            raise ProviderError(str(exc)) from exc
