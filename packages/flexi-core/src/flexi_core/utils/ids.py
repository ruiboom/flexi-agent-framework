from __future__ import annotations

from ulid import ULID


def new_run_id() -> str:
    return f"run_{ULID()}"


def new_event_id() -> str:
    return f"evt_{ULID()}"
