"""Live progress over server-sent events: named steps (each with active/done), then the answer written word by word.

Shared by the AI features so they all report their progress the same way."""
from __future__ import annotations

import asyncio
import json
import re
from typing import AsyncIterator, Awaitable, Callable

STEP_PAUSE = 0.35      # minimum time a quick step stays visible, so the user can follow it
WORD_DELAY = 0.018


def sse(obj: dict) -> str:
    return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n"


def step(step_id: str, state: str) -> str:
    return sse({"type": "step", "id": step_id, "state": state})


async def pause() -> None:
    await asyncio.sleep(STEP_PAUSE)


async def with_pings(work: Awaitable, queue: "asyncio.Queue | None" = None) -> AsyncIterator[str | object]:
    """Await `work` while yielding SSE comments every 10 s (keeps proxies from closing the stream).
    If a `queue` is given, the progress messages (dicts) put in it by the work are forwarded as SSE events as they arrive.
    The last item yielded is a `Done(result)` marker."""
    task = asyncio.ensure_future(work)
    ticks = 0
    try:
        while True:
            done, _ = await asyncio.wait({task}, timeout=1 if queue is not None else 10)
            while queue is not None and not queue.empty():
                yield sse(queue.get_nowait())
            if done:
                yield Done(task.result())
                return
            ticks += 1
            if queue is None or ticks % 10 == 0:
                yield ": ping\n\n"
    finally:
        if not task.done():
            task.cancel()


class Done:
    def __init__(self, value):
        self.value = value


async def words(event: str, key: str, text: str, id_value: str | None = None) -> AsyncIterator[str]:
    """Write `text` word by word as `event` messages."""
    for chunk in re.findall(r"\S+\s*|\s+", text):
        msg = {"type": event, "text": chunk}
        if id_value is not None:
            msg[key] = id_value
        yield sse(msg)
        await asyncio.sleep(WORD_DELAY)


async def run_stream(steps: list[tuple[str, str]], work: Awaitable[dict], split: Callable[[dict], tuple[dict, list[tuple[dict, str]]]],
                     wait_step: int | None = None, events: "asyncio.Queue | None" = None) -> AsyncIterator[str]:
    """Run `work` (an awaitable returning the full answer) while showing named steps, then write the answer word by word.

    `wait_step` is the step that really spans the work (default: the last one); earlier steps are paced while it runs,
    later ones are paced once it has finished. `split(result)` returns (result with its streamed texts blanked,
    [(event fields, text)]); each text is then written word by word as `text` events carrying those fields."""
    from fastapi import HTTPException

    wait = len(steps) - 1 if wait_step is None else wait_step
    yield sse({"type": "steps", "steps": [{"id": i, "label": l} for i, l in steps]})
    task = asyncio.ensure_future(work)
    try:
        for idx, (sid, _label) in enumerate(steps):
            yield step(sid, "active")
            if idx == wait:
                async for item in with_pings(asyncio.shield(task), events):
                    if isinstance(item, str):
                        yield item
            else:
                await pause()
            if idx == wait and task.exception() is not None:
                break
            yield step(sid, "done")
        result = task.result()
    except HTTPException as exc:
        yield sse({"type": "error", "message": str(exc.detail)})
        return
    except Exception:
        yield sse({"type": "error", "message": "Le traitement a échoué. Réessayez dans un instant."})
        return
    finally:
        if not task.done():
            task.cancel()
    skeleton, chunks = split(result)
    yield sse({"type": "result", "result": skeleton})
    for fields, text in chunks:
        async for part in words("text", "_", text):
            msg = json.loads(part[5:])
            msg.pop("_", None)
            msg.update(fields)
            yield sse(msg)
    yield sse({"type": "done"})


def stream_response(gen):
    from fastapi.responses import StreamingResponse
    return StreamingResponse(gen, media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no", "Connection": "keep-alive"})
