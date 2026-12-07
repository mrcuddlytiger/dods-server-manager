"""Setup wizard and dashboard cards. Thin wrapper over dodsm.services.setup / jobs."""

import asyncio
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from dodsm.services import setup
from dodsm.services.process import ProcessError
from dodsm.services.profiles import NAME_RE, AddonSpec, Profile, ProfileError
from dodsm.services.query import query_server
from dodsm.services.updates import installed_build
from dodsm.web.routes.profiles import _render, _store, perform_action, read_form

router = APIRouter()

STEPS = ["Welcome", "Name and folder", "Basics", "Network", "Bots", "Review and install"]
FIELDS = [
    "name", "install_dir", "hostname", "max_players", "start_map", "lan_only", "consent",
    "bots_on", "bots", "hard",
]  # fmt: skip
DEFAULTS = {
    "name": "my-server",
    "install_dir": "",
    "hostname": "My DoD:S Server",
    "max_players": "24",
    "start_map": "dod_avalanche",
    "lan_only": "on",
    "consent": "",
    "bots_on": "on",
    "bots": "8",
    "hard": "",
}


def _wanted_addons(v: dict[str, str]) -> list[AddonSpec]:
    """The bots the user asked for. Installed (with Metamod) by setup; kept for retries."""
    if v["bots_on"] != "on":
        return []
    return [AddonSpec(name="rcbot2", bots=int(v["bots"]), supermode=v["hard"] == "on")]


def build_profile(v: dict[str, str]) -> Profile:
    try:
        return Profile(
            name=v["name"].strip(),
            install_dir=Path(v["install_dir"].strip()),
            hostname=v["hostname"].strip(),
            max_players=int(v["max_players"]),
            start_map=v["start_map"].strip(),
            mapcycle=[v["start_map"].strip()],
            lan_only=v["lan_only"] == "on",
            addons=_wanted_addons(v),
        )
    except ValueError as e:
        raise ProfileError(str(e)) from e


def validate_step(request: Request, step: int, v: dict[str, str]) -> None:
    """Raise ProfileError with a plain message if this step's answers are not usable."""
    if step == 1:
        prereq = setup.check_prereqs(Path(v["install_dir"] or setup.default_install_dir(".")))
        if not prereq.steam_reachable:
            raise ProfileError("Cannot reach Steam. Check your connection, firewall and antivirus.")
        if not prereq.srcds64_cached and v["consent"] != "on":
            raise ProfileError("Please tick the box to accept the download described above.")
    elif step == 2:
        if not NAME_RE.match(v["name"].strip()):
            raise ProfileError("Name: use letters, digits, '-' and '_' only (max 48 characters).")
        if not v["install_dir"].strip():
            raise ProfileError("Choose a folder for the server.")
        store = _store(request)
        if store.exists(v["name"].strip()):
            existing = store.load(v["name"].strip())
            if existing.install_dir.resolve() != Path(v["install_dir"].strip()).resolve():
                raise ProfileError(f"A server named '{v['name'].strip()}' already exists.")
    elif step >= 3:
        if step >= 5 and v["bots_on"] == "on":
            try:
                ok = 1 <= int(v["bots"]) <= min(32, int(v["max_players"]))
            except ValueError:
                ok = False
            if not ok:
                raise ProfileError("Bots: enter a number from 1 up to the max players.")
        build_profile(v)


def _page(request: Request, step: int, v: dict[str, str], error: str | None = None) -> HTMLResponse:
    ctx: dict = {"step": step, "steps": STEPS, "v": v, "error": error, "maps": setup.START_MAPS}
    if step in (1, 2):
        path = Path(v["install_dir"].strip() or setup.default_install_dir(v["name"] or "my-server"))
        ctx["prereq"] = setup.check_prereqs(path)
        ctx["download_warning"] = setup.DOWNLOAD_WARNING
    return _render(request, "wizard.html", ctx, 422 if error else 200)


def _suggested_folder(request: Request, name: str) -> Path:
    """Next to the servers you already have, otherwise the default location."""
    store = _store(request)
    for existing in reversed(store.list()):
        try:
            parent = store.load(existing).install_dir.parent
        except ProfileError:
            continue
        if parent.is_dir() and parent != parent.parent:
            return parent / name
    return setup.default_install_dir(name)


@router.get("/wizard", response_class=HTMLResponse)
def wizard_start(request: Request) -> HTMLResponse:
    v = dict(DEFAULTS)
    v["install_dir"] = str(_suggested_folder(request, v["name"]))
    return _page(request, 1, v)


@router.post("/wizard", response_class=HTMLResponse)
async def wizard_step(request: Request) -> Response:
    form = await read_form(request)
    v = {k: form.get(k, DEFAULTS[k]) for k in FIELDS}
    step = int(form.get("step", "1"))
    if step == 4:  # an unchecked checkbox is simply absent from the form
        v["lan_only"] = form.get("lan_only", "")
    if step == 1 and "consent" not in form:
        v["consent"] = ""
    if step == 5:
        v["bots_on"] = form.get("bots_on", "")
        v["hard"] = form.get("hard", "")
    if form.get("action") == "back":
        return _page(request, max(1, step - 1), v)
    try:
        await run_in_threadpool(validate_step, request, step, v)
    except ProfileError as e:
        return _page(request, step, v, str(e))
    return _page(request, min(step + 1, len(STEPS)), v)


def _setup_work(request: Request, profile: Profile, big: bool):
    store = _store(request)

    def work(progress):
        setup.run_setup(profile, store, progress, big)

    return work


@router.post("/wizard/install")
async def wizard_install(request: Request) -> Response:
    form = await read_form(request)
    v = {k: form.get(k, DEFAULTS[k]) for k in FIELDS}
    try:
        profile = build_profile(v)
        validate_step(request, 2, v)
        store = _store(request)
        if not store.exists(profile.name):
            store.create(profile)
    except ProfileError as e:
        return _page(request, 6, v, str(e))
    request.app.state.jobs.start(profile.name, _setup_work(request, profile, v["consent"] == "on"))
    return RedirectResponse(f"/wizard/install/{profile.name}", status_code=303)


@router.get("/wizard/install/{name}", response_class=HTMLResponse)
def install_page(request: Request, name: str) -> HTMLResponse:
    if not request.app.state.jobs.get(name):
        raise HTTPException(404, "No setup is running for that server.")
    return _render(request, "wizard_install.html", {"name": name})


@router.get("/wizard/job/{name}", response_class=HTMLResponse)
def job_fragment(request: Request, name: str) -> HTMLResponse:
    job = request.app.state.jobs.get(name)
    if not job:
        raise HTTPException(404)
    ctx: dict = {"job": job, "name": name, "tail": job.lines[-40:]}
    if job.state == "done":
        p = _store(request).load(name)
        ctx.update(address=setup.join_address(p), steam_url=setup.steam_join_url(p))
    return _render(request, "wizard_job.html", ctx)


@router.post("/wizard/retry/{name}")
async def retry(request: Request, name: str) -> Response:
    form = await read_form(request)
    try:
        p = _store(request).load(name)
    except ProfileError as e:
        raise HTTPException(404, str(e)) from e
    request.app.state.jobs.start(name, _setup_work(request, p, form.get("consent") == "on"))
    return RedirectResponse(f"/wizard/install/{name}", status_code=303)


async def _card(request: Request, name: str, errors: dict[str, str] | None = None) -> dict:
    card = await _card_state(request, name)
    card["error"] = (errors or {}).get(name, "")
    card["running"] = card["light"] in ("green", "amber") and card["line"] != "Installing..."
    card["installing"] = card["line"] == "Installing..."
    latest = request.app.state.supervisor.latest_build
    try:
        have = installed_build(_store(request).load(name).install_dir)
    except ProfileError:
        have = None
    card["needs_update"] = bool(latest and have and latest != have)
    return card


async def _card_state(request: Request, name: str) -> dict:
    try:
        p = _store(request).load(name)
    except ProfileError:
        return {"name": name, "light": "grey", "line": "Profile is damaged"}
    run = request.app.state.manager.status(name)
    base = {"name": name, "address": setup.join_address(p), "max_players": p.max_players}
    if not run.running:
        job = request.app.state.jobs.get(name)
        if job and job.state == "running":
            return {**base, "light": "amber", "line": "Installing...", "label": "installing"}
        return {**base, "light": "grey", "line": run.note or "Stopped", "label": "stopped"}
    info = await run_in_threadpool(query_server, p)
    if info is None:
        return {**base, "light": "amber", "line": "Starting up...", "label": "starting"}
    return {
        **base, "light": "green", "label": "running",
        "line": f"{info.map} - {info.players}/{info.max_players} players",
        "map": info.map, "humans": max(0, info.players - info.bots), "bots": info.bots,
        "max_players": info.max_players,
    }  # fmt: skip


async def _cards_page(request: Request, errors: dict[str, str] | None = None) -> HTMLResponse:
    names = _store(request).list()
    items = await asyncio.gather(*(_card(request, n, errors) for n in names))
    return _render(request, "cards.html", {"cards": items})


@router.get("/cards", response_class=HTMLResponse)
async def cards(request: Request) -> HTMLResponse:
    return await _cards_page(request)


@router.post("/cards/{name}/{action}", response_class=HTMLResponse)
async def card_action(request: Request, name: str, action: str) -> HTMLResponse:
    """Start/stop/restart from a dashboard card; returns the refreshed cards."""
    if action not in ("start", "stop", "restart"):
        raise HTTPException(404)
    await read_form(request)
    errors: dict[str, str] = {}
    try:
        await run_in_threadpool(perform_action, request.app, name, action)
    except (ProfileError, ProcessError) as e:
        errors[name] = str(e)
    return await _cards_page(request, errors)
