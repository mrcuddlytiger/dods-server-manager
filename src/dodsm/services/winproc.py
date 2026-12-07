"""Windows helpers: start helper programs without a console window, and hide a window.

Without these, every `netsh`/`powershell`/`steamcmd` the app runs from a window-less app
flashes a console window on screen.
"""

import subprocess
import sys
import time
from collections.abc import Callable

import psutil

# Pass as `creationflags=NO_WINDOW` to subprocess calls. 0 off Windows.
NO_WINDOW: int = getattr(subprocess, "CREATE_NO_WINDOW", 0)

SW_HIDE = 0


def _visible_windows(pid: int) -> list[int]:
    """Handles of the visible top-level windows owned by this process (Windows only)."""
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _lparam):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd):
            found.append(hwnd)
        return True

    user32.EnumWindows(visit, 0)
    return found


def _hide(hwnd: int) -> None:
    import ctypes

    ctypes.windll.user32.ShowWindow(hwnd, SW_HIDE)


def hide_windows_of(
    pid: int,
    timeout: float = 40.0,
    interval: float = 0.03,
    settle: float = 2.0,
    windows: Callable[[int], list[int]] = _visible_windows,
    hide: Callable[[int], None] = _hide,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    alive: Callable[[int], bool] = psutil.pid_exists,
) -> int:
    """Keep hiding any visible window of `pid` until it has been quiet for `settle` seconds.

    The game server draws its own console window a moment after it starts and ignores requests
    to start hidden (tested), so this watches for it. Returns how many windows were hidden.
    The app's Console tab shows the same output, so the window is redundant.
    """
    start = clock()
    hidden = 0
    last_hidden: float | None = None
    while clock() - start < timeout and alive(pid):
        for hwnd in windows(pid):
            hide(hwnd)
            hidden += 1
            last_hidden = clock()
        if last_hidden is not None and clock() - last_hidden >= settle:
            break
        sleep(interval)
    return hidden
