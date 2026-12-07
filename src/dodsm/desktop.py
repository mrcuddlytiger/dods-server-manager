"""Desktop shell: a native window around the local web UI, plus a tray icon.

Closing the window hides it; servers keep running. Only the tray's Quit exits the app.
All logic stays in dodsm.services; this module only wires up the window.
"""

import threading
import time
from pathlib import Path

import httpx
import uvicorn
from fastapi import FastAPI

from dodsm.app import WEB_DIR, create_app
from dodsm.services.process import SupervisorThread

TITLE = "DoD:S Server Manager"
ICON = WEB_DIR / "static" / "dodsm.ico"


def already_running(port: int) -> bool:
    """True if a DoD:S Server Manager already answers on this port (single instance)."""
    try:
        r = httpx.get(f"http://127.0.0.1:{port}/api/health", timeout=1.0)
        return r.status_code == 200 and r.json().get("status") == "ok"
    except (httpx.HTTPError, ValueError):
        return False


def start_server(port: int) -> tuple[uvicorn.Server, SupervisorThread, FastAPI]:
    app = create_app(check_updates=True)
    supervisor = SupervisorThread(app.state.supervisor)
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, name="dodsm-web", daemon=True).start()
    for _ in range(100):
        if server.started:
            supervisor.start()
            return server, supervisor, app
        time.sleep(0.1)
    raise RuntimeError(f"The web server did not start on port {port} (is the port in use?).")


def ask_stop_servers(names: list[str]) -> bool:
    """Windows Yes/No box. Yes stops the servers; No leaves them running without the app."""
    import ctypes

    text = "\n".join(
        [
            f"These servers are running: {', '.join(names)}.",
            "",
            "Yes: stop them and quit.",
            "No: quit but leave them running (they will not be restarted if they crash",
            "until the app is opened again).",
        ]
    )
    return ctypes.windll.user32.MessageBoxW(0, text, TITLE, 0x24 | 0x40000) == 6  # YESNO|TOPMOST


def run_desktop(port: int = 8765, icon: Path = ICON) -> None:
    import webview  # imported late: needs a display and WebView2
    from infi.systray import SysTrayIcon

    server, supervisor, app = start_server(port)
    window = webview.create_window(TITLE, f"http://127.0.0.1:{port}/", width=1100, height=800)
    quitting = threading.Event()

    def on_closing() -> bool:
        if quitting.is_set():
            return True
        window.hide()  # keep running in the tray
        return False

    def show(_: object = None) -> None:
        window.show()

    def quit_app(_: object = None) -> None:
        running = [n for n in app.state.profiles.list() if app.state.manager.status(n).running]
        if running and ask_stop_servers(running):
            app.state.supervisor.stop_all()
        quitting.set()
        window.destroy()

    window.events.closing += on_closing
    tray = SysTrayIcon(
        str(icon), TITLE, (("Open", None, show),), on_quit=quit_app, default_menu_index=0
    )
    tray.start()
    try:
        webview.start()
    finally:
        tray.shutdown()
        supervisor.stop()
        server.should_exit = True
