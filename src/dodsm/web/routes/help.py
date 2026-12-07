"""Help pages: the console command cheat sheet. Static data from data/commands.json."""

import json
from importlib.resources import files

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from dodsm.web.routes.profiles import _render, _store

router = APIRouter()


def load_commands() -> list[dict]:
    return json.loads((files("dodsm") / "data" / "commands.json").read_text(encoding="utf-8"))


@router.get("/commands", response_class=HTMLResponse)
def commands_page(request: Request, server: str = "") -> HTMLResponse:
    names = _store(request).list()
    chosen = server if server in names else (names[0] if names else "")
    ctx = {"groups": load_commands(), "servers": names, "chosen": chosen}
    return _render(request, "commands.html", ctx)
