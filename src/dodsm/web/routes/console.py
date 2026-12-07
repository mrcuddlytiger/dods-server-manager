"""Server status, live log (SSE) and RCON console. Thin wrapper over the services."""

import asyncio
import html
import json
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from sse_starlette.sse import EventSourceResponse
from starlette.concurrency import run_in_threadpool

from dodsm.services.profiles import Profile, ProfileError
from dodsm.services.query import query_server
from dodsm.services.rcon import RconError, run_command
from dodsm.web.routes.profiles import _render, _store, read_form

router = APIRouter()


def _load(request: Request, name: str) -> Profile:
    try:
        return _store(request).load(name)
    except ProfileError as e:
        raise HTTPException(404, str(e)) from e


@router.get("/profiles/{name}/status", response_class=HTMLResponse)
async def status_fragment(request: Request, name: str) -> HTMLResponse:
    p = _load(request, name)
    run = request.app.state.manager.status(name)
    if not run.running:
        return HTMLResponse("<span>Stopped</span>")
    info = await run_in_threadpool(query_server, p)
    if info is None:
        return HTMLResponse("<span>Running, starting up or not answering queries yet</span>")
    who = ", ".join(info.player_names) or "nobody"
    return HTMLResponse(
        f"<span>Map <strong>{html.escape(info.map)}</strong> &middot; "
        f"players <strong>{info.players}/{info.max_players}</strong> ({html.escape(who)})</span>"
    )


@router.get("/profiles/{name}/console", response_class=HTMLResponse)
def console_page(request: Request, name: str, cmd: str = "") -> HTMLResponse:
    p = _load(request, name)
    return _render(request, "console.html", {"p": p, "prefill": cmd[:200]})


@router.post("/profiles/{name}/rcon", response_class=HTMLResponse)
async def rcon(request: Request, name: str) -> HTMLResponse:
    form = await read_form(request)
    p = _load(request, name)
    command = form.get("command", "").strip()
    if not command:
        return HTMLResponse("")
    try:
        reply = await run_in_threadpool(run_command, p, command)
        cls = "reply"
    except RconError as e:
        reply, cls = str(e), "error"
    return HTMLResponse(
        f'<div class="cmd">&gt; {html.escape(command)}</div>'
        f'<pre class="{cls}">{html.escape(reply)}</pre>'
    )


@router.get("/profiles/{name}/console/stream")
async def stream(request: Request, name: str) -> EventSourceResponse:
    """Tail the server's console.log as Server-Sent Events."""
    run = request.app.state.manager
    _load(request, name)

    async def events():
        path: Path | None = None
        pos = 0
        sent_initial = False
        while not await request.is_disconnected():
            log = run._read(name).get("log")
            path = Path(log) if log else None
            if path and path.exists():
                size = path.stat().st_size
                if not sent_initial:
                    for line in run.tail_log(name, 100):
                        yield {"data": json.dumps(line)}
                    pos, sent_initial = size, True
                elif size < pos:  # server restarted, log rotated
                    pos = 0
                elif size > pos:
                    with path.open("rb") as f:
                        f.seek(pos)
                        chunk = f.read()
                    pos = size
                    for line in chunk.decode("utf-8", errors="replace").splitlines():
                        yield {"data": json.dumps(line)}
            await asyncio.sleep(0.5)

    return EventSourceResponse(events())
