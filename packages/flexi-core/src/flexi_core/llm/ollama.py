"""Ollama chat model factory."""
from __future__ import annotations

import os

from langchain_ollama import ChatOllama

from flexi_core.config.schemas import ModelSpec


def build_chat_model(spec: ModelSpec) -> ChatOllama:
    """Build a ChatOllama instance from a ModelSpec.

    Honours OLLAMA_HOST env var for the base URL; defaults to localhost:11434.
    """
    base_url = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
    options = dict(spec.options or {})
    return ChatOllama(
        model=spec.name,
        base_url=base_url,
        **options,
    )
