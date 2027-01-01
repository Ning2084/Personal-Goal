"""Shared SSE transport. Always terminate explicitly and stop work on disconnect."""
import asyncio
import json
import logging
from uuid import uuid4

import anyio
from fastapi import HTTPException
from fastapi.responses import StreamingResponse

from goalos.observability.execution import events_to, public_error

log = logging.getLogger(__name__)


def stream_response(handler):
    queue = asyncio.Queue()
    tid = uuid4().hex

    async def run():
        with events_to(queue.put_nowait):
            try:
                result = await handler(tid, queue.put_nowait)
                queue.put_nowait({"type": "done", **result, "trace_id": tid})
            except Exception as exc:
                if isinstance(exc, HTTPException) and exc.__cause__:
                    exc = exc.__cause__
                code, message = public_error(exc)
                log.warning("Stream stopped trace=%s error=%s", tid, type(exc).__name__)
                queue.put_nowait({"type": "error", "code": code, "message": message, "trace_id": tid})
            finally:
                queue.put_nowait(None)

    async def gen():
        task = asyncio.create_task(run())
        try:
            yield 'data: ' + json.dumps({"type": "start", "trace_id": tid}) + '\n\n'
            while True:
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=8)
                except TimeoutError:
                    yield ": heartbeat\n\n"
                    continue
                if item is None:
                    break
                yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"
        finally:
            if not task.done():
                task.cancel()
            with anyio.CancelScope(shield=True):
                await asyncio.gather(task, return_exceptions=True)

    return StreamingResponse(gen(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})
