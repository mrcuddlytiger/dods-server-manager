"""Folder browse button: opens the native dialog on this PC and returns the refreshed field."""

import re

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from starlette.concurrency import run_in_threadpool

from dodsm.services import dialogs
from dodsm.web.routes.profiles import read_form

router = APIRouter()


@router.post("/pick-folder", response_class=HTMLResponse)
async def pick_folder(request: Request) -> HTMLResponse:
    form = await read_form(request)
    field = form.get("field", "")
    if not re.fullmatch(r"[a-z_]{1,30}", field):
        raise HTTPException(400, "bad field")
    current = form.get(field, "")
    chosen = await run_in_threadpool(dialogs.pick_folder, current, "Choose a folder")
    macros = request.app.state.templates.get_template("_macros.html").module
    value = chosen.replace("\\", "/") if chosen else current
    form_id = form.get("form_id", "")
    if not re.fullmatch(r"[a-z]{0,20}", form_id):
        raise HTTPException(400, "bad form")
    label = form.get("label", "Folder")
    return HTMLResponse(str(macros.folder_field(field, value, label, form_id)))
