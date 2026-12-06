"""Obtain the 64-bit launcher srcds_win64.exe on the user's PC.

The DoD:S server (app 232290) only ships a 32-bit srcds.exe. The 64-bit launcher exists only in
the TF2 dedicated server (app 232250). We do not redistribute it: we find it on the user's PC, or
download the TF2 server into a temporary folder, copy out the one file, and delete the rest.
"""

import hashlib
import os
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path

import platformdirs

from dodsm.services.steamcmd import (
    InstallError,
    Progress,
    default_steamcmd_dir,
    ensure_steamcmd,
    free_space_gb,
    run_steamcmd,
)

TF2_SERVER_APP_ID = "232250"
EXE_NAME = "srcds_win64.exe"
# Known-good build seen in S1. A different hash only produces a warning (Valve updates it).
KNOWN_SHA256 = "339a61a86121165e05429f7361de44e6549ef2aceed6d3549a6186606d6aa97e"
TF2_DOWNLOAD_GB = 10.5
TF2_DISK_GB = 14.0
TF2_SUCCESS_MARKER = f"Success! App '{TF2_SERVER_APP_ID}' fully installed"

DOWNLOAD_WARNING = (
    f"The 64-bit launcher ({EXE_NAME}) is only distributed inside Valve's Team Fortress 2 "
    f"dedicated server. To get this one small file, the app must download about "
    f"{TF2_DOWNLOAD_GB:g} GB and use up to {TF2_DISK_GB:g} GB of disk space temporarily. "
    "Everything except the launcher is deleted afterwards, and the launcher is kept for reuse."
)


def cache_path() -> Path:
    return Path(platformdirs.user_data_dir("dodsm", appauthor=False)) / "cache" / EXE_NAME


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def candidate_tf2_dirs(extra: list[Path] | None = None) -> list[Path]:
    """Places an existing TF2 dedicated server might live (Steam libraries are not scanned)."""
    names = ("Team Fortress 2 Dedicated Server", "tf2server", "TF2 Dedicated Server")
    roots = [Path(p) for k in ("ProgramFiles(x86)", "ProgramFiles") if (p := os.environ.get(k))]
    found = [r / "Steam" / "steamapps" / "common" / n for r in roots for n in names]
    return [*(extra or []), *found]


def find_existing(extra_dirs: list[Path] | None = None) -> Path | None:
    cached = cache_path()
    if cached.is_file():
        return cached
    for d in candidate_tf2_dirs(extra_dirs):
        if (d / EXE_NAME).is_file():
            return d / EXE_NAME
    return None


def _check_hash(path: Path, progress: Progress) -> None:
    if sha256_of(path) != KNOWN_SHA256:
        progress(
            f"Note: this {EXE_NAME} differs from the build tested with this app. "
            "That is normal after a Valve update; if the server fails to start, report it."
        )


def ensure_srcds_win64(
    install_dir: Path,
    progress: Progress = lambda _: None,
    confirm_download: Callable[[str], bool] = lambda _: False,
    steamcmd_dir: Path | None = None,
    extra_dirs: list[Path] | None = None,
    temp_parent: Path | None = None,
) -> Path:
    """Put srcds_win64.exe in install_dir and return its path.

    Order: already there, app cache, existing TF2 server, then download (only if
    confirm_download(warning) returns True; the default declines).
    """
    target = install_dir / EXE_NAME
    if target.is_file():
        return target
    source = find_existing(extra_dirs)
    if source is not None:
        progress(f"Using existing {source}")
    else:
        source = _download(progress, confirm_download, steamcmd_dir, temp_parent)
    _check_hash(source, progress)
    shutil.copy2(source, target)
    progress(f"Installed {EXE_NAME} into {install_dir}")
    return target


def _download(
    progress: Progress,
    confirm_download: Callable[[str], bool],
    steamcmd_dir: Path | None,
    temp_parent: Path | None,
) -> Path:
    if not confirm_download(DOWNLOAD_WARNING):
        raise InstallError(
            f"{EXE_NAME} is needed for a 64-bit server and was not downloaded. "
            "Run the install again and accept the download, or point the app at an "
            "existing TF2 dedicated server."
        )
    parent = temp_parent or Path(tempfile.gettempdir())
    parent.mkdir(parents=True, exist_ok=True)
    free = free_space_gb(parent)
    if free < TF2_DISK_GB:
        raise InstallError(
            f"Only {free:.1f} GB free where the temporary download goes; "
            f"{TF2_DISK_GB:g} GB is needed. Free some space and try again."
        )
    exe = ensure_steamcmd(steamcmd_dir or default_steamcmd_dir(), progress)
    tmp = Path(tempfile.mkdtemp(prefix="dodsm-tf2-", dir=parent))
    try:
        args = [
            "+force_install_dir", str(tmp),
            "+login", "anonymous",
            "+app_update", TF2_SERVER_APP_ID, "validate",
            "+quit",
        ]  # fmt: skip
        progress(f"Downloading the TF2 dedicated server (app {TF2_SERVER_APP_ID}) into {tmp}")
        ok = False
        errors: list[str] = []
        for attempt in (1, 2):  # same first-run "Missing configuration" retry as the DoD:S install
            errors = []
            for line in run_steamcmd(exe, args):
                progress(line)
                if TF2_SUCCESS_MARKER in line:
                    ok = True
                if "ERROR!" in line:
                    errors.append(line)
            if ok:
                break
            if attempt == 1:
                progress("Download did not finish; retrying once...")
        launcher = tmp / EXE_NAME
        if not ok or not launcher.is_file():
            detail = f" SteamCMD said: {errors[-1]}" if errors else ""
            raise InstallError(f"The TF2 server download did not finish.{detail}")
        cached = cache_path()
        cached.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(launcher, cached)
        progress(f"Cached {EXE_NAME} for reuse at {cached}")
        return cached
    finally:
        progress("Deleting the temporary TF2 download...")
        shutil.rmtree(tmp, ignore_errors=True)
