"""Firewall buttons. Each one shows a Windows permission prompt; nothing happens silently."""

from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from starlette.concurrency import run_in_threadpool

from dodsm.services import firewall
from dodsm.services.profiles import ProfileError
from dodsm.web.routes.profiles import _store, read_form

router = APIRouter()


def _back(name: str, notice: str = "", error: str = "") -> RedirectResponse:
    q = f"?net_error={quote(error)}" if error else f"?net_notice={quote(notice)}"
    return RedirectResponse(f"/profiles/{name}{q}#network", status_code=303)


@router.post("/profiles/{name}/firewall/{action}")
async def change(request: Request, name: str, action: str) -> Response:
    if action not in ("add", "remove"):
        raise HTTPException(404)
    await read_form(request)
    try:
        p = _store(request).load(name)
    except ProfileError as e:
        raise HTTPException(404, str(e)) from e
    try:
        fn = firewall.apply_rule if action == "add" else firewall.delete_rule
        await run_in_threadpool(fn, p)
    except firewall.FirewallError as e:
        return _back(name, error=str(e))
    return _back(
        name, notice="Firewall rule added." if action == "add" else "Firewall rule removed."
    )
