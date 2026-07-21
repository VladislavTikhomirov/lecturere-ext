"""Abstract LLM provider interface.

Every call into a language model must go through a concrete implementation of
:class:`LLMProvider`. ``Purpose`` distinguishes call sites so different
backends can pick model sizes appropriate for the workload.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from enum import Enum
from typing import AsyncIterator, Iterator, List, Optional


class Purpose(str, Enum):
    """Call-site classes — providers may map each to a different model."""

    GENERATION = "generation"       # Final answer to the user
    THINKING = "thinking"            # Lightweight chain-of-thought
    VISION = "vision"                # Image-aware analysis
    SUMMARY = "summary"              # Community summarisation
    QUERY_EXPANSION = "query_expansion"
    SYNTHESIS = "synthesis"          # Web-fallback synthesis
    CLASSIFIER = "classifier"        # Query complexity classification
    EXTRACTION = "extraction"        # Entity / relationship extraction


class ProviderError(RuntimeError):
    """Raised when an LLM call fails."""


class LLMProvider(ABC):
    """Provider interface — implementations must satisfy all five methods."""

    purpose: Purpose
    model: str

    @abstractmethod
    def generate(
        self,
        prompt: str,
        *,
        json_mode: bool = False,
        images: Optional[List[str]] = None,
        timeout: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        """Return the full response as a single string."""

    @abstractmethod
    def generate_stream(
        self,
        prompt: str,
        *,
        images: Optional[List[str]] = None,
        timeout: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> Iterator[str]:
        """Yield response tokens/text fragments as they arrive."""

    async def agenerate(
        self,
        prompt: str,
        *,
        json_mode: bool = False,
        images: Optional[List[str]] = None,
        timeout: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        """Async wrapper — defaults to running ``generate`` in a thread."""
        import asyncio

        return await asyncio.to_thread(
            self.generate,
            prompt,
            json_mode=json_mode,
            images=images,
            timeout=timeout,
            max_tokens=max_tokens,
        )

    async def agenerate_stream(
        self,
        prompt: str,
        *,
        images: Optional[List[str]] = None,
        timeout: Optional[float] = None,
        max_tokens: Optional[int] = None,
    ) -> AsyncIterator[str]:
        """Async streaming wrapper — pulls each chunk via ``asyncio.to_thread``."""
        import asyncio

        it = self.generate_stream(
            prompt, images=images, timeout=timeout, max_tokens=max_tokens,
        )

        def _next():
            try:
                return next(it)
            except StopIteration:
                return None

        while True:
            chunk = await asyncio.to_thread(_next)
            if chunk is None:
                break
            yield chunk
