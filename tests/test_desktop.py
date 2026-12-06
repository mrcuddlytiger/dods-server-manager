import threading
import time

import uvicorn

from dodsm.app import create_app
from dodsm.desktop import ICON, already_running


def test_icon_is_a_valid_ico():
    data = ICON.read_bytes()
    assert data[:4] == b"\x00\x00\x01\x00"


def test_already_running_detects_server_and_absence():
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    assert not already_running(port)
    server = uvicorn.Server(
        uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="error")
    )
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(50):
        if server.started:
            break
        time.sleep(0.1)
    try:
        assert already_running(port)
    finally:
        server.should_exit = True
