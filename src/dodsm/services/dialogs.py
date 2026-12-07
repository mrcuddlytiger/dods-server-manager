"""Native folder and file pickers. Each runs in its own process so it never blocks the app."""

import subprocess
import sys
from pathlib import Path

_SCRIPT = """
import sys, tkinter as tk
from tkinter import filedialog
mode, initial, title, pattern = sys.argv[1:5]
root = tk.Tk()
root.withdraw()
root.attributes("-topmost", True)
if mode == "folder":
    print(filedialog.askdirectory(initialdir=initial or None, title=title, mustexist=False))
else:
    print(filedialog.askopenfilename(initialdir=initial or None, title=title,
                                     filetypes=[(title, pattern), ("All files", "*.*")]))
"""


def _nearest_existing(initial: str) -> str:
    if not initial:
        return ""
    p = Path(initial)
    while not p.exists() and p != p.parent:
        p = p.parent  # open at the nearest folder that exists
    return str(p) if p.exists() else ""


def _run(mode: str, initial: str, title: str, pattern: str, timeout: float) -> str | None:
    try:
        out = subprocess.run(  # argument list, no shell
            [sys.executable, "-I", "-c", _SCRIPT, mode, _nearest_existing(initial), title, pattern],
            capture_output=True, text=True, timeout=timeout, check=False,
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired):
        return None
    chosen = out.stdout.strip()
    return str(Path(chosen)) if chosen else None


def pick_folder(
    initial: str = "", title: str = "Choose a folder", timeout: float = 600.0
) -> str | None:
    """Show the folder dialog. Returns the chosen folder, or None if cancelled."""
    return _run("folder", initial, title, "", timeout)


def pick_file(
    initial: str = "", title: str = "Choose a file", pattern: str = "*.*", timeout: float = 600.0
) -> str | None:
    """Show the open-file dialog. Returns the chosen file, or None if cancelled."""
    return _run("file", initial, title, pattern, timeout)
