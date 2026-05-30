"""WebSocket live event stream for a run."""
from __future__ import annotations

from contextlib import suppress

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from flexi_core.persistence.db import get_run, load_events

router = APIRouter()


@router.websocket("/ws/runs/{run_id}/events")
async def run_event_stream(ws: WebSocket, run_id: str):
    # FastAPI WebSocket routes don't get a Request; pull deps off ws.app.state.
    pubsub = ws.app.state.pubsub
    settings = ws.app.state.settings

    await ws.accept()

    record = await get_run(settings.DB_PATH, run_id)
    if record is None:
        await ws.send_json({"type": "error", "message": f"run '{run_id}' not found"})
        await ws.close()
        return

    after_seq_param = ws.query_params.get("since")
    try:
        after_seq = int(after_seq_param) if after_seq_param is not None else -1
    except ValueError:
        after_seq = -1

    # Register on the live topic FIRST so events emitted between now and the
    # backlog read aren't lost. Drain backlog, then drain queue, dedup on event_id.
    queue = pubsub.register(run_id)
    sent_event_ids: set[str] = set()

    try:
        backlog = await load_events(settings.DB_PATH, run_id, after_seq=after_seq)
        for evt in backlog:
            if evt["event_id"] in sent_event_ids:
                continue
            sent_event_ids.add(evt["event_id"])
            await ws.send_json({"type": "event", **evt})

        # Drain live queue until the run signals end-of-stream (None sentinel).
        while True:
            fe = await queue.get()
            if fe is None:
                break
            if fe.event_id in sent_event_ids:
                continue
            sent_event_ids.add(fe.event_id)
            try:
                await ws.send_json({"type": "event", **fe.to_dict()})
            except WebSocketDisconnect:
                return

        # Run terminated; report final status.
        record = await get_run(settings.DB_PATH, run_id)
        final_status = record.status if record else "ended"
        with suppress(Exception):
            await ws.send_json({"type": "end", "status": final_status})
    finally:
        pubsub.unregister(run_id, queue)
        with suppress(Exception):
            await ws.close()
