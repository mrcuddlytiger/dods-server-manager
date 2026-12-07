"""Add-ons (Metamod:Source, RCBot2, SourceMod): pinned downloads, safe install and removal."""

import hashlib
import json
import os
import shutil
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import platformdirs

from dodsm.services.profiles import AddonSpec, Profile, ProfileStore
from dodsm.services.rcon import RconError, run_command
from dodsm.services.steamcmd import InstallError, Progress

CATALOG_PATH = Path(__file__).parent.parent / "data" / "addons.json"
MANIFEST = ".dodsm-addons.json"


class AddonError(Exception):
    """User-facing add-on problem."""


@dataclass(frozen=True)
class Addon:
    name: str
    title: str
    version: str
    url: str
    sha256: str
    requires: list[str] = field(default_factory=list)
    opt_in: bool = False
    disclaimer: str = ""
    note: str = ""


def load_catalog() -> dict[str, Addon]:
    raw = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    return {name: Addon(name=name, **data) for name, data in raw.items()}


def game_dir(profile: Profile) -> Path:
    return profile.install_dir / "dod"


def downloads_dir() -> Path:
    return Path(platformdirs.user_data_dir("dodsm", appauthor=False)) / "downloads"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(addon: Addon, progress: Progress, cache: Path | None = None) -> Path:
    """Download the pinned zip (or reuse the cached copy) and verify its SHA-256."""
    cache = cache or downloads_dir()
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / f"{addon.sha256}.zip"
    if target.exists() and sha256_file(target) == addon.sha256:
        progress(f"Using cached {addon.title} {addon.version}")
        return target
    progress(f"Downloading {addon.title} {addon.version}")
    part = target.with_suffix(".part")
    try:
        with httpx.stream("GET", addon.url, follow_redirects=True, timeout=60) as r:
            r.raise_for_status()
            with part.open("wb") as f:
                for chunk in r.iter_bytes(1 << 16):
                    f.write(chunk)
    except httpx.HTTPError as e:
        part.unlink(missing_ok=True)
        raise AddonError(f"Could not download {addon.title}: {e}") from e
    if sha256_file(part) != addon.sha256:
        part.unlink(missing_ok=True)
        raise AddonError(
            f"The downloaded {addon.title} file does not match the expected checksum, so it "
            "was thrown away. It may have changed upstream; report this."
        )
    part.replace(target)
    return target


def safe_extract(zip_path: Path, dest: Path) -> list[str]:
    """Extract into dest, refusing paths that escape it. Returns relative file paths."""
    dest = dest.resolve()
    written = []
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            out = (dest / info.filename).resolve()
            if dest != out and dest not in out.parents:
                raise AddonError(f"Unsafe path in add-on archive: {info.filename}")
            if info.is_dir():
                out.mkdir(parents=True, exist_ok=True)
                continue
            out.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, out.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            written.append(out.relative_to(dest).as_posix())
    return written


# --- manifest ----------------------------------------------------------------------------
def _manifest_path(profile: Profile) -> Path:
    return game_dir(profile) / MANIFEST


def read_manifest(profile: Profile) -> dict[str, dict]:
    try:
        return json.loads(_manifest_path(profile).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _write_manifest(profile: Profile, data: dict[str, dict]) -> None:
    _manifest_path(profile).write_text(json.dumps(data, indent=2), encoding="utf-8")


def installed_addons(profile: Profile) -> dict[str, str]:
    return {name: info["version"] for name, info in read_manifest(profile).items()}


def _sync_profile(
    store: ProfileStore, profile: Profile, wanted: dict[str, AddonSpec] | None = None
) -> Profile:
    """Make profile.addons match what is installed (keeps bot settings).

    `wanted` holds settings chosen before installing (e.g. the wizard's bot count) that a
    dependency's sync must not lose.
    """
    old = {**(wanted or {}), **{a.name: a for a in profile.addons}}
    specs = [
        old.get(n) or AddonSpec(name=n)  # type: ignore[arg-type]
        for n in installed_addons(profile)
    ]
    return store.update(profile.name, addons=[s.model_dump() for s in specs])


# --- install / remove --------------------------------------------------------------------
def install_addon(
    profile: Profile,
    store: ProfileStore,
    name: str,
    progress: Progress = lambda _: None,
    accept_disclaimer: bool = False,
    cache: Path | None = None,
) -> Profile:
    catalog = load_catalog()
    if name not in catalog:
        raise AddonError(f"Unknown add-on '{name}'. Choices: {', '.join(catalog)}.")
    addon = catalog[name]
    if addon.opt_in and not accept_disclaimer:
        raise AddonError(f"{addon.title} needs you to accept this first:\n{addon.disclaimer}")
    if not (game_dir(profile)).is_dir():
        raise AddonError("Install the server first; its 'dod' folder does not exist yet.")
    wanted = {a.name: a for a in profile.addons}  # survives the dependency's own sync
    for dep in addon.requires:
        if dep not in installed_addons(profile):
            profile = install_addon(profile, store, dep, progress, False, cache)
    manifest = read_manifest(profile)
    if name in manifest:
        _delete_files(profile, manifest[name]["files"])  # reinstall cleanly
    zip_path = fetch(addon, progress, cache)
    progress(f"Installing {addon.title}")
    files = safe_extract(zip_path, game_dir(profile))
    manifest = read_manifest(profile)
    manifest[name] = {"version": addon.version, "files": files}
    _write_manifest(profile, manifest)
    progress(f"{addon.title} {addon.version} installed ({len(files)} files)")
    return _sync_profile(store, profile, wanted)


def _delete_files(profile: Profile, files: list[str]) -> None:
    root = game_dir(profile).resolve()
    for rel in files:
        path = (root / rel).resolve()
        if root in path.parents:
            path.unlink(missing_ok=True)
    for rel in sorted({str(Path(f).parent) for f in files}, key=len, reverse=True):
        d = root / rel
        while d != root and d.is_dir() and not any(d.iterdir()):
            d.rmdir()
            d = d.parent


def remove_addon(profile: Profile, store: ProfileStore, name: str) -> Profile:
    manifest = read_manifest(profile)
    if name not in manifest:
        raise AddonError(f"'{name}' is not installed.")
    needed_by = [n for n in manifest if n != name and name in load_catalog()[n].requires]
    if needed_by:
        raise AddonError(f"Remove {', '.join(needed_by)} first; it needs {name}.")
    _delete_files(profile, manifest.pop(name)["files"])
    _write_manifest(profile, manifest)
    return _sync_profile(store, profile)


# --- RCBot2 waypoints --------------------------------------------------------------------
def waypoints_dir(profile: Profile) -> Path:
    return game_dir(profile) / "addons" / "rcbot2" / "waypoints" / "dod"


def add_waypoint_file(profile: Profile, source: Path) -> Path:
    if source.suffix.lower() != ".rcw":
        raise AddonError("Waypoint files end in .rcw.")
    if not source.is_file():
        raise AddonError(f"File not found: {source}")
    waypoints_dir(profile).mkdir(parents=True, exist_ok=True)
    return Path(shutil.copy2(source, waypoints_dir(profile) / source.name))


def open_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    os.startfile(path)  # type: ignore[attr-defined]  # Windows only (v1)


# --- SourceMod map voting ----------------------------------------------------------------
VOTING_PLUGINS = ("rockthevote.smx", "nominations.smx", "mapchooser.smx")


def _plugins(profile: Profile) -> Path:
    return game_dir(profile) / "addons" / "sourcemod" / "plugins"


def map_voting_enabled(profile: Profile) -> bool:
    return all((_plugins(profile) / p).exists() for p in VOTING_PLUGINS)


def set_map_voting(profile: Profile, enabled: bool) -> None:
    if "sourcemod" not in installed_addons(profile):
        raise AddonError("Map voting needs SourceMod, which is not installed.")
    plugins, disabled = _plugins(profile), _plugins(profile) / "disabled"
    src, dst = (disabled, plugins) if enabled else (plugins, disabled)
    dst.mkdir(parents=True, exist_ok=True)
    for name in VOTING_PLUGINS:
        if (src / name).exists():
            shutil.move(str(src / name), str(dst / name))


__all__ = [
    "Addon", "AddonError", "InstallError", "add_waypoint_file", "install_addon",
    "installed_addons", "load_catalog", "map_voting_enabled", "remove_addon", "set_map_voting",
    "waypoints_dir",
]  # fmt: skip


# --- verify on a running server ----------------------------------------------------------
@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    detail: str


def verify_addons(
    profile: Profile,
    run=run_command,
    wait: float = 25.0,
    sleep=time.sleep,
) -> list[Check]:
    """Ask the running server whether each installed add-on is loaded (`meta list`, `sm version`).

    Metamod only activates after a map change, so if it is not active yet we change to the
    start map once and look again.
    """
    installed = installed_addons(profile)
    if not installed:
        return []
    try:
        meta = run(profile, "meta list")
        if "Unknown command" in meta:
            run(profile, f"changelevel {profile.start_map}")
            waited = 0.0
            while "Unknown command" in meta and waited < wait:
                sleep(3)
                waited += 3
                meta = run(profile, "meta list")
    except RconError as e:
        return [Check(n, False, str(e)) for n in installed]
    active = "Unknown command" not in meta
    checks = [Check("metamod", active, "active" if active else "not active after a map change")]
    if "rcbot2" in installed:
        ok = active and "rcbot" in meta.lower()
        checks.append(Check("rcbot2", ok, "loaded" if ok else "not listed by `meta list`"))
    if "sourcemod" in installed:
        try:
            reply = run(profile, "sm version") if active else ""
        except RconError as e:
            reply = str(e)
        ok = "sourcemod version" in reply.lower()
        checks.append(Check("sourcemod", ok, "loaded" if ok else "not loaded"))
    return checks
