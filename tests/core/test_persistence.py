from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from flexi_core.persistence.db import (
    get_run,
    init_db,
    list_runs,
    load_events,
    save_event,
    save_run,
    update_run,
)


@pytest.mark.asyncio
async def test_run_and_event_roundtrip(tmp_path: Path):
    db = tmp_path / "test.db"
    await init_db(db)
    rec = await save_run(
        db,
        run_id="run_x",
        workflow_name="hello",
        workflow_yaml="kind: Workflow\n",
        inputs={"question": "hi"},
    )
    assert rec.run_id == "run_x"
    await update_run(db, "run_x", status="running")
    runs = await list_runs(db)
    assert runs and runs[0].run_id == "run_x"
    assert runs[0].status == "running"

    await save_event(db, event_id="evt_1", run_id="run_x", seq=1, kind="run.started", payload={"workflow": "hello"})
    await save_event(db, event_id="evt_2", run_id="run_x", seq=2, kind="agent.message", payload={"agent": "greeter", "content": "hi"})
    events = await load_events(db, "run_x")
    assert [e["seq"] for e in events] == [1, 2]
    assert events[1]["payload"]["content"] == "hi"

    later = await load_events(db, "run_x", after_seq=1)
    assert [e["seq"] for e in later] == [2]


@pytest.mark.asyncio
async def test_user_id_roundtrip(tmp_path: Path):
    db = tmp_path / "test.db"
    await init_db(db)

    # default omitted -> stored as NULL, returned as None
    rec = await save_run(
        db, run_id="r1", workflow_name="w", workflow_yaml="", inputs={}
    )
    assert rec.user_id is None
    fetched = await get_run(db, "r1")
    assert fetched is not None and fetched.user_id is None

    # explicit user_id -> stored and round-tripped
    rec2 = await save_run(
        db, run_id="r2", workflow_name="w", workflow_yaml="", inputs={}, user_id="u-42"
    )
    assert rec2.user_id == "u-42"
    fetched2 = await get_run(db, "r2")
    assert fetched2 is not None and fetched2.user_id == "u-42"

    # list_runs surfaces user_id too
    runs = {r.run_id: r.user_id for r in await list_runs(db)}
    assert runs == {"r1": None, "r2": "u-42"}
