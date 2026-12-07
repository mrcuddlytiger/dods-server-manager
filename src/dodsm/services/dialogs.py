"""Native folder and file pickers. Each runs in its own process so it never blocks the app."""

import subprocess
import sys
from pathlib import Path

from dodsm.services.winproc import NO_WINDOW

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


def run_dialog_script(args: list[str]) -> None:
    """Run the dialog in this process (used by the packaged app's --dodsm-dialog)."""
    sys.argv = ["dialog", *args]
    exec(compile(_SCRIPT, "<dialog>", "exec"), {"__name__": "__main__"})


def _nearest_existing(initial: str) -> str:
    if not initial:
        return ""
    p = Path(initial)
    while not p.exists() and p != p.parent:
        p = p.parent  # open at the nearest folder that exists
    return str(p) if p.exists() else ""


def _run(mode: str, initial: str, title: str, pattern: str, timeout: float) -> str | None:
    try:
        args = [mode, _nearest_existing(initial), title, pattern]
        if getattr(sys, "frozen", False):  # packaged app: sys.executable is the app, not Python
            cmd = [sys.executable, "--dodsm-dialog", *args]
        else:
            cmd = [sys.executable, "-I", "-c", _SCRIPT, *args]
        out = subprocess.run(  # argument list, no shell
            cmd,
            capture_output=True, text=True, timeout=timeout, check=False,
            creationflags=NO_WINDOW,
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
