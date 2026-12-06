"""Desktop shell: a native window around the local web UI, plus a tray icon.

Closing the window hides it; servers keep running. Only the tray's Quit exits the app.
All logic stays in dodsm.services; this module only wires up the window.
"""

import threading
import time
from pathlib import Path

import httpx
import uvicorn

from dodsm.app import WEB_DIR, create_app

TITLE = "DoD:S Server Manager"
ICON = WEB_DIR / "static" / "dodsm.ico"


def already_running(port: int) -> bool:
    """True if a DoD:S Server Manager already answers on this port (single instance)."""
    try:
        r = httpx.get(f"http://127.0.0.1:{port}/api/health", timeout=1.0)
        return r.status_code == 200 and r.json().get("status") == "ok"
    except (httpx.HTTPError, ValueError):
        return False


def start_server(port: int) -> uvicorn.Server:
    config = uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, name="dodsm-web", daemon=True).start()
    for _ in range(100):
        if server.started:
            return server
        time.sleep(0.1)
    raise RuntimeError(f"The web server did not start on port {port} (is the port in use?).")


def run_desktop(port: int = 8765, icon: Path = ICON) -> None:
    import webview  # imported late: needs a display and WebView2
    from infi.systray import SysTrayIcon

    server = start_server(port)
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
        # B3: ask before stopping when servers are running.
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
        server.should_exit = True
