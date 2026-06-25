"""Pluggable LLM provider layer.

Retrieval code should depend only on the abstract :class:`LLMProvider` defined
here, never on a specific backend (Ollama, Anthropic, etc.). Pick a provider
through :func:`get_provider`; swap backends through the ``LLM_MODE`` env var.
"""
from .base import LLMProvider, ProviderError, Purpose
from .factory import get_provider

__all__ = ["LLMProvider", "ProviderError", "Purpose", "get_provider"]
