"""Bots page: count, live list, behaviour settings, roster. Wrapper over services.bots."""

from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from dodsm.services import bots as svc
from dodsm.services.profiles import Profile, ProfileError
from dodsm.services.rcon import RconError
from dodsm.web.routes.profiles import _render, _store, read_form

router = APIRouter()


def _load(request: Request, name: str) -> Profile:
    try:
        return _store(request).load(name)
    except ProfileError as e:
        raise HTTPException(404, str(e)) from e


def _running(request: Request, name: str) -> bool:
    return request.app.state.manager.status(name).running


def _back(name: str, notice: str = "", error: str = "", anchor: str = "") -> RedirectResponse:
    q = f"?error={quote(error)}" if error else (f"?notice={quote(notice)}" if notice else "")
    return RedirectResponse(f"/profiles/{name}/bots{q}{anchor}", status_code=303)


def _live_note(running: bool) -> str:
    return "Applied to the running server." if running else "Applied when the server starts."


@router.get("/profiles/{name}/bots", response_class=HTMLResponse)
def bots_page(request: Request, name: str, notice: str = "", error: str = "") -> HTMLResponse:
    p = svc.adopt_installed(_load(request, name), _store(request))
    spec = svc.rcbot_spec(p)
    ctx = {
        "p": p, "tab": "bots", "notice": notice, "error": error, "spec": spec,
        "settings": svc.current_settings(p) if spec else {}, "groups": svc.GROUPS,
        "all_settings": svc.SETTINGS, "roster": svc.read_roster(p) if spec else [],
        "teams": svc.TEAMS, "classes": svc.CLASSES, "running": _running(request, name),
    }  # fmt: skip
    return _render(request, "bots.html", ctx)


async def _live_fragment(request: Request, p: Profile, error: str = "") -> HTMLResponse:
    people, problem = [], error
    if _running(request, p.name):
        try:
            people = await run_in_threadpool(svc.live_players, p)
        except RconError as e:
            problem = problem or str(e)
    else:
        problem = problem or "The server is stopped."
    ctx = {"p": p, "people": people, "problem": problem, "running": _running(request, p.name)}
    return _render(request, "bots_live.html", ctx)


@router.get("/profiles/{name}/bots/live", response_class=HTMLResponse)
async def live(request: Request, name: str) -> HTMLResponse:
    return await _live_fragment(request, _load(request, name))


@router.post("/profiles/{name}/bots/kick", response_class=HTMLResponse)
async def kick(request: Request, name: str) -> HTMLResponse:
    form = await read_form(request)
    p = _load(request, name)
    error = ""
    try:
        await run_in_threadpool(svc.kick, p, int(form.get("userid", "")))
    except (svc.BotError, RconError, ValueError) as e:
        error = str(e) if not isinstance(e, ValueError) else "Pick a bot from the list."
    return await _live_fragment(request, p, error)


@router.post("/profiles/{name}/bots/count")
async def count(request: Request, name: str) -> Response:
    form = await read_form(request)
    p = _load(request, name)
    running = _running(request, name)
    try:
        n = int(form.get("bots", ""))
        await run_in_threadpool(
            svc.set_count, p, _store(request), n, form.get("hard") == "on", live=running
        )
    except ValueError:
        return _back(name, error="Bots: enter a whole number.")
    except (svc.BotError, ProfileError, RconError) as e:
        return _back(name, error=str(e))
    return _back(name, notice=f"Saved {n} bots. {_live_note(running)}")


@router.post("/profiles/{name}/bots/remove-all")
async def remove_all(request: Request, name: str) -> Response:
    await read_form(request)
    p = _load(request, name)
    if not _running(request, name):
        return _back(name, error="The server is stopped, so there are no bots to remove.")
    try:
        await run_in_threadpool(svc.remove_all_now, p)
    except (svc.BotError, RconError) as e:
        return _back(name, error=str(e))
    return _back(
        name, notice="Bots are leaving. The saved count is unchanged and returns on restart."
    )


@router.post("/profiles/{name}/bots/settings")
async def settings(request: Request, name: str) -> Response:
    form = await read_form(request)
    p = _load(request, name)
    running = _running(request, name)
    # unchecked boxes are absent from a form, so a missing bool means "off"
    form = {**{s.key: "0" for s in svc.SETTINGS if s.kind == "bool"}, **form}
    try:
        await run_in_threadpool(svc.save_settings, p, _store(request), form, live=running)
    except (svc.BotError, ProfileError, RconError) as e:
        return _back(name, error=str(e), anchor="#settings")
    return _back(name, notice=f"Bot settings saved. {_live_note(running)}", anchor="#settings")


@router.post("/profiles/{name}/bots/settings/reset")
async def settings_reset(request: Request, name: str) -> Response:
    await read_form(request)
    p = _load(request, name)
    running = _running(request, name)
    try:
        await run_in_threadpool(svc.reset_settings, p, _store(request), live=running)
    except (svc.BotError, ProfileError, RconError) as e:
        return _back(name, error=str(e), anchor="#settings")
    return _back(name, notice="Bot settings reset to RCBot2's defaults.", anchor="#settings")


@router.post("/profiles/{name}/bots/roster/add")
async def roster_add(request: Request, name: str) -> Response:
    form = await read_form(request)
    p = _load(request, name)
    try:
        svc.add_roster_bot(p, form)
    except svc.BotError as e:
        return _back(name, error=str(e), anchor="#roster")
    return _back(
        name, notice=f"Added {form.get('name', '').strip()} to the roster.", anchor="#roster"
    )


@router.post("/profiles/{name}/bots/roster/{bot_id}")
async def roster_save(request: Request, name: str, bot_id: int) -> Response:
    form = await read_form(request)
    p = _load(request, name)
    try:
        svc.save_roster_bot(p, bot_id, form)
    except svc.BotError as e:
        return _back(name, error=str(e), anchor="#roster")
    notice = "Roster saved. Bots already on the server keep their old details until they rejoin."
    return _back(name, notice=notice, anchor="#roster")


@router.post("/profiles/{name}/bots/roster/{bot_id}/delete")
async def roster_delete(request: Request, name: str, bot_id: int) -> Response:
    await read_form(request)
    p = _load(request, name)
    try:
        svc.delete_roster_bot(p, bot_id)
    except svc.BotError as e:
        return _back(name, error=str(e), anchor="#roster")
    return _back(name, notice="Removed from the roster.", anchor="#roster")
