"""Create a Windows shortcut (.lnk) that opens the app without a console window."""

import os
import subprocess
import sys
from pathlib import Path

from dodsm.app import WEB_DIR
from dodsm.services.winproc import NO_WINDOW

# The script is constant. Paths reach it through environment variables, never through string
# building, so nothing a user types can become PowerShell code.
_SCRIPT = (
    "$dir = $env:DODSM_DIR; "
    "if (-not $dir) { $dir = [Environment]::GetFolderPath($env:DODSM_KIND) }; "
    "$lnk = Join-Path $dir 'DoD-S Server Manager.lnk'; "
    "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk); "
    "$s.TargetPath = $env:DODSM_TARGET; $s.Arguments = $env:DODSM_ARGS; "
    "$s.WorkingDirectory = $env:DODSM_CWD; $s.IconLocation = $env:DODSM_ICON; "
    "$s.Description = 'Install and run Day of Defeat: Source servers'; $s.Save(); "
    "Write-Output $lnk"
)


class ShortcutError(Exception):
    """User-facing shortcut problem."""


def windowless_python() -> Path:
    exe = Path(sys.executable)
    pyw = exe.with_name("pythonw.exe")
    return pyw if pyw.exists() else exe


def create_shortcut(kind: str = "Desktop", folder: Path | None = None, run=subprocess.run) -> Path:
    """kind: 'Desktop' or 'Programs' (the Start menu). folder overrides it (used by tests)."""
    if kind not in ("Desktop", "Programs"):
        raise ShortcutError("kind must be Desktop or Programs")
    frozen = bool(getattr(sys, "frozen", False))  # the packaged app is its own launcher
    env = {
        **os.environ,
        "DODSM_KIND": kind,
        "DODSM_DIR": str(folder) if folder else "",
        "DODSM_TARGET": str(Path(sys.executable)) if frozen else str(windowless_python()),
        "DODSM_ARGS": "" if frozen else "-m dodsm app",
        "DODSM_CWD": str(Path.home()),
        "DODSM_ICON": str(WEB_DIR / "static" / "dodsm.ico"),
    }
    try:
        out = run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", _SCRIPT],
            capture_output=True, text=True, timeout=30, check=False, env=env,
            creationflags=NO_WINDOW,
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ShortcutError(f"Could not run PowerShell: {e}") from e
    if out.returncode != 0 or not out.stdout.strip():
        raise ShortcutError(
            f"Could not create the shortcut: {out.stderr.strip() or 'unknown error'}"
        )
    return Path(out.stdout.strip().splitlines()[-1])
