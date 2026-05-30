"""Pre-load Ollama models so the first agent call doesn't pay the cold-start tax.

Calls Ollama's /api/generate with a 1-token prompt and `keep_alive`, which is
the documented way to pin a model in memory. Errors are returned as strings;
the engine logs them but doesn't fail the run.
"""
from __future__ import annotations

import asyncio
import os
import time
from dataclasses import dataclass

import httpx


@dataclass
class WarmResult:
    model: str
    ok: bool
    latency_ms: int
    error: str | None = None


async def warm_ollama_model(name: str, *, host: str | None = None, keep_alive: str = "10m") -> WarmResult:
    base = host or os.environ.get("OLLAMA_HOST", "http://localhost:11434")
    started = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=300.0) as c:
            r = await c.post(
                f"{base.rstrip('/')}/api/generate",
                json={
                    "model": name,
                    "prompt": "hi",
                    "stream": False,
                    "options": {"num_predict": 1, "temperature": 0},
                    "keep_alive": keep_alive,
                },
            )
            r.raise_for_status()
        return WarmResult(model=name, ok=True, latency_ms=int((time.monotonic() - started) * 1000))
    except Exception as e:  # noqa: BLE001
        return WarmResult(
            model=name,
            ok=False,
            latency_ms=int((time.monotonic() - started) * 1000),
            error=str(e),
        )


async def warm_ollama_models(names: list[str], *, host: str | None = None) -> list[WarmResult]:
    if not names:
        return []
    return list(
        await asyncio.gather(
            *(warm_ollama_model(n, host=host) for n in names),
            return_exceptions=False,
        )
    )
