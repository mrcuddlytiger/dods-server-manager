"""First-run setup: prerequisite checks, defaults, and the install-and-configure sequence."""

from dataclasses import dataclass, field
from pathlib import Path

import httpx
import platformdirs

from dodsm.services.addons import install_addon
from dodsm.services.config import write_config
from dodsm.services.install import MIN_FREE_GB, install_server
from dodsm.services.netinfo import server_host
from dodsm.services.profiles import Profile, ProfileStore, get_rcon_password
from dodsm.services.srcds64 import DOWNLOAD_WARNING, EXE_NAME, ensure_srcds_win64, find_existing
from dodsm.services.steamcmd import STEAMCMD_URL, Progress, free_space_gb

# Maps shipped with DoD:S (checked against the installed dod/maps folder once installed).
START_MAPS = [
    "dod_anzio", "dod_avalanche", "dod_charlie", "dod_chemille", "dod_donner", "dod_escape",
    "dod_falaise", "dod_flash", "dod_glider", "dod_jagd", "dod_kalt", "dod_kraftstoff",
    "dod_merderet", "dod_northbound", "dod_saints", "dod_sevastopol", "dod_switch",
    "dod_vicenza", "dod_zalec",
]  # fmt: skip


@dataclass
class Prereqs:
    free_gb: float
    needs_gb: float
    steam_reachable: bool
    srcds64_cached: bool
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.free_gb >= self.needs_gb and self.steam_reachable


def default_install_dir(name: str) -> Path:
    docs = Path(platformdirs.user_documents_dir())
    base = Path.home() if "onedrive" in str(docs).lower() else docs
    return base / "DoDServers" / name


def steam_reachable(timeout: float = 4.0) -> bool:
    try:
        return httpx.head(STEAMCMD_URL, timeout=timeout, follow_redirects=True).status_code < 400
    except httpx.HTTPError:
        return False


def folder_warnings(path: Path) -> list[str]:
    out = []
    if " " in str(path):
        out.append("The folder path contains spaces; some tools dislike that.")
    if "onedrive" in str(path).lower():
        out.append("This folder is inside OneDrive; syncing a game server is slow.")
    return out


def check_prereqs(path: Path, reachable: bool | None = None) -> Prereqs:
    """Free space for the DoD:S server (and the 64-bit launcher download if needed)."""
    cached = find_existing() is not None
    probe = path
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    return Prereqs(
        free_gb=free_space_gb(probe),
        needs_gb=MIN_FREE_GB,
        steam_reachable=steam_reachable() if reachable is None else reachable,
        srcds64_cached=cached,
        warnings=folder_warnings(path),
    )


def run_setup(
    profile: Profile,
    store: ProfileStore,
    progress: Progress,
    allow_big_download: bool,
    steamcmd_dir: Path | None = None,
) -> None:
    """Install the server, get srcds_win64.exe, write configs. Safe to run again (resumable)."""
    store.ensure_rcon(profile)  # password into the keychain first
    profile = store.load(profile.name)
    install_server(profile.install_dir, progress=progress, steamcmd_dir=steamcmd_dir)
    ensure_srcds_win64(
        profile.install_dir,
        progress=progress,
        confirm_download=lambda _msg: allow_big_download,
        steamcmd_dir=steamcmd_dir,
    )
    if any(a.name == "rcbot2" and a.bots > 0 for a in profile.addons):
        profile = install_addon(profile, store, "rcbot2", progress)  # keeps the bot settings
    progress("Writing server.cfg, mapcycle.txt and motd.txt")
    write_config(profile, get_rcon_password(profile))
    progress("Setup complete.")


def join_address(profile: Profile) -> str:
    return f"{server_host(profile)}:{profile.game_port}"


def steam_join_url(profile: Profile) -> str:
    return f"steam://connect/{join_address(profile)}"


__all__ = [
    "DOWNLOAD_WARNING", "EXE_NAME", "START_MAPS", "Prereqs", "check_prereqs",
    "default_install_dir", "folder_warnings", "join_address", "run_setup", "steam_join_url",
]  # fmt: skip
