"""Is a newer DoD:S server build available? Compares the installed build with Steam's public one."""

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

from dodsm.services.steamcmd import (
    DODS_APP_ID,
    InstallError,
    default_steamcmd_dir,
    run_steamcmd,
    steamcmd_exe,
)

BUILD_RE = re.compile(r'"buildid"\s+"(\d+)"')


@dataclass(frozen=True)
class UpdateStatus:
    installed: str | None
    latest: str | None

    @property
    def available(self) -> bool:
        return bool(self.installed and self.latest and self.installed != self.latest)


def installed_build(install_dir: Path) -> str | None:
    manifest = install_dir / "steamapps" / f"appmanifest_{DODS_APP_ID}.acf"
    try:
        m = BUILD_RE.search(manifest.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return None
    return m.group(1) if m else None


def parse_public_build(text: str) -> str | None:
    """The build id of the 'public' branch in `app_info_print` output."""
    branches = text.find('"branches"')
    if branches < 0:
        return None
    public = text.find('"public"', branches)
    if public < 0:
        return None
    m = BUILD_RE.search(text, public)
    return m.group(1) if m else None


def latest_build(
    steamcmd_dir: Path | None = None,
    run: Callable[[Path, list[str]], Iterator[str]] = run_steamcmd,
) -> str | None:
    exe = steamcmd_exe(steamcmd_dir or default_steamcmd_dir())
    if not exe.exists():
        raise InstallError("SteamCMD is not installed yet; install a server first.")
    args = ["+login", "anonymous", "+app_info_update", "1", "+app_info_print", DODS_APP_ID, "+quit"]
    return parse_public_build("\n".join(run(exe, args)))


def check_update(
    install_dir: Path,
    steamcmd_dir: Path | None = None,
    run: Callable[[Path, list[str]], Iterator[str]] = run_steamcmd,
) -> UpdateStatus:
    return UpdateStatus(installed_build(install_dir), latest_build(steamcmd_dir, run))
