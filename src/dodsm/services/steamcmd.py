"""Download and run SteamCMD."""

import shutil
import subprocess
import zipfile
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import platformdirs

from dodsm.services.winproc import NO_WINDOW

STEAMCMD_URL = "https://steamcdn-a.akamaihd.net/client/installer/steamcmd.zip"
DODS_APP_ID = "232290"

Progress = Callable[[str], None]


class InstallError(Exception):
    """A failure with a message that is safe to show to the user."""


def default_steamcmd_dir() -> Path:
    return Path(platformdirs.user_data_dir("dodsm", appauthor=False)) / "steamcmd"


def steamcmd_exe(steamcmd_dir: Path) -> Path:
    return steamcmd_dir / "steamcmd.exe"


def ensure_steamcmd(steamcmd_dir: Path, progress: Progress = lambda _: None) -> Path:
    """Download and unpack SteamCMD if missing, run it once so it can self-update."""
    exe = steamcmd_exe(steamcmd_dir)
    if exe.exists():
        return exe
    steamcmd_dir.mkdir(parents=True, exist_ok=True)
    zip_path = steamcmd_dir / "steamcmd.zip"
    progress(f"Downloading SteamCMD from {STEAMCMD_URL}")
    try:
        with httpx.stream("GET", STEAMCMD_URL, follow_redirects=True, timeout=30) as r:
            r.raise_for_status()
            with zip_path.open("wb") as f:
                for chunk in r.iter_bytes():
                    f.write(chunk)
    except httpx.HTTPError as e:
        raise InstallError(
            f"Could not download SteamCMD ({e}). Check your internet connection, and that a "
            "firewall or antivirus is not blocking this app."
        ) from e
    with zipfile.ZipFile(zip_path) as z:
        for name in z.namelist():  # refuse paths that would escape the folder
            if Path(name).is_absolute() or ".." in Path(name).parts:
                raise InstallError("SteamCMD download contained an unsafe path.")
        z.extractall(steamcmd_dir)
    zip_path.unlink()
    if not exe.exists():
        raise InstallError("SteamCMD download did not contain steamcmd.exe.")
    progress("Running SteamCMD once so it can update itself (this takes a minute)...")
    # First run self-updates and often exits non-zero; that is expected.
    for _ in run_steamcmd(exe, ["+quit"]):
        pass
    return exe


def run_steamcmd(exe: Path, args: list[str]) -> Iterator[str]:
    """Run SteamCMD, yielding output lines (progress uses \\r, so split on both)."""
    proc = subprocess.Popen(
        [str(exe), *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        cwd=exe.parent,
        creationflags=NO_WINDOW,
    )
    assert proc.stdout is not None
    buf = b""
    while chunk := proc.stdout.read(1):
        if chunk in (b"\r", b"\n"):
            if buf:
                yield buf.decode("utf-8", "replace")
                buf = b""
        else:
            buf += chunk
    if buf:
        yield buf.decode("utf-8", "replace")
    code = proc.wait()
    yield f"[steamcmd exit code {code}]"


def free_space_gb(path: Path) -> float:
    probe = path
    while not probe.exists():
        probe = probe.parent
    return shutil.disk_usage(probe).free / 1024**3
