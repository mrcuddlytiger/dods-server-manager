"""FastAPI app factory. Routes stay thin; logic lives in dodsm.services."""

import secrets
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from dodsm import __version__
from dodsm.services.jobs import JobRunner
from dodsm.services.process import ProcessManager, Supervisor
from dodsm.services.profiles import ProfileStore
from dodsm.web.routes import addons as addon_routes
from dodsm.web.routes import bots as bot_routes
from dodsm.web.routes import console as console_routes
from dodsm.web.routes import dialogs as dialog_routes
from dodsm.web.routes import firewall as firewall_routes
from dodsm.web.routes import help as help_routes
from dodsm.web.routes import maintenance as maintenance_routes
from dodsm.web.routes import profiles as profile_routes
from dodsm.web.routes import wizard as wizard_routes

WEB_DIR = Path(__file__).parent / "web"


def create_app(
    store: ProfileStore | None = None,
    manager: ProcessManager | None = None,
    check_updates: bool = False,
) -> FastAPI:
    app = FastAPI(title="DoD:S Server Manager", version=__version__)
    # Session token: every state-changing request must carry it (CSRF protection).
    app.state.token = secrets.token_urlsafe(32)
    app.state.version = __version__
    app.state.profiles = store or ProfileStore()
    app.state.manager = manager or ProcessManager()
    app.state.jobs = JobRunner()
    app.state.supervisor = Supervisor(
        app.state.manager, app.state.profiles, check_updates=check_updates
    )
    app.state.templates = Jinja2Templates(directory=WEB_DIR / "templates")
    app.mount("/static", StaticFiles(directory=WEB_DIR / "static"), name="static")

    @app.get("/", response_class=HTMLResponse)
    def dashboard(request: Request, notice: str = "") -> HTMLResponse:
        return app.state.templates.TemplateResponse(
            request,
            "dashboard.html",
            {
                "version": __version__,
                "token": app.state.token,
                "servers": app.state.profiles.list(),
                "notice": notice,
            },
        )

    app.include_router(addon_routes.router)
    app.include_router(bot_routes.router)
    app.include_router(firewall_routes.router)
    app.include_router(maintenance_routes.router)
    app.include_router(wizard_routes.router)
    app.include_router(dialog_routes.router)
    app.include_router(help_routes.router)
    app.include_router(console_routes.router)
    app.include_router(profile_routes.router)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    return app
