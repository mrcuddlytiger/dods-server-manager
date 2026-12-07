"""Native folder-picker dialog. Runs in its own process so it never blocks or crashes the app."""

import subprocess
import sys
from pathlib import Path

_SCRIPT = """
import sys, tkinter as tk
from tkinter import filedialog
root = tk.Tk()
root.withdraw()
root.attributes("-topmost", True)
print(filedialog.askdirectory(initialdir=sys.argv[1] or None, title=sys.argv[2], mustexist=False))
"""


def pick_folder(
    initial: str = "", title: str = "Choose a folder", timeout: float = 600.0
) -> str | None:
    """Show the folder dialog. Returns the chosen folder, or None if cancelled."""
    start = initial
    p = Path(initial) if initial else None
    while p is not None and not p.exists() and p != p.parent:
        p = p.parent  # open at the nearest folder that exists
        start = str(p)
    try:
        out = subprocess.run(  # argument list, no shell
            [sys.executable, "-I", "-c", _SCRIPT, start if p else "", title],
            capture_output=True, text=True, timeout=timeout, check=False,
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired):
        return None
    chosen = out.stdout.strip()
    return str(Path(chosen)) if chosen else None
