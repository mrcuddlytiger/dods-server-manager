"""Config backups and restore. The RCON password is never stored in a backup."""

import json
import re
import zipfile
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import platformdirs

from dodsm.services.profiles import Profile, ProfileError, ProfileStore

KEEP = 10
# What a backup holds, relative to <install>/dod
FILES = ["cfg/server.cfg", "cfg/autoexec.cfg", "cfg/motd.txt", "cfg/mapcycle.txt"]
FOLDERS = ["addons/rcbot2/config", "addons/sourcemod/configs"]
SECRET = re.compile(r"^\s*rcon_password\b.*$", re.MULTILINE | re.IGNORECASE)
PROFILE_ENTRY = "profile.json"


class BackupError(Exception):
    """User-facing backup problem."""


@dataclass(frozen=True)
class BackupInfo:
    path: Path
    created: datetime
    size_kb: int


def backups_dir(name: str, data_dir: Path | None = None) -> Path:
    base = data_dir or Path(platformdirs.user_data_dir("dodsm", appauthor=False))
    return base / "backups" / name


def _files(profile: Profile) -> list[Path]:
    game = profile.install_dir / "dod"
    found = [game / f for f in FILES if (game / f).is_file()]
    for folder in FOLDERS:
        d = game / folder
        if d.is_dir():
            found += [p for p in sorted(d.rglob("*")) if p.is_file()]
    return found


def create_backup(profile: Profile, data_dir: Path | None = None, keep: int = KEEP) -> Path:
    game = profile.install_dir / "dod"
    out_dir = backups_dir(profile.name, data_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now()
    target = out_dir / f"{stamp.strftime('%Y%m%d-%H%M%S-%f')}.zip"
    while target.exists():  # two backups in one clock tick must not overwrite each other
        stamp += timedelta(microseconds=1)
        target = out_dir / f"{stamp.strftime('%Y%m%d-%H%M%S-%f')}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(PROFILE_ENTRY, profile.model_dump_json(indent=2))
        for path in _files(profile):
            rel = path.relative_to(game).as_posix()
            data = path.read_bytes()
            if rel == "cfg/server.cfg":
                data = SECRET.sub(
                    "// rcon_password is not stored in backups", data.decode("utf-8", "replace")
                ).encode()
            z.writestr(f"dod/{rel}", data)
    for old in sorted(out_dir.glob("*.zip"))[:-keep]:
        old.unlink()
    return target


def list_backups(name: str, data_dir: Path | None = None) -> list[BackupInfo]:
    d = backups_dir(name, data_dir)
    if not d.is_dir():
        return []
    items = []
    for p in sorted(d.glob("*.zip"), reverse=True):
        stamp = datetime.strptime(p.stem, "%Y%m%d-%H%M%S-%f")
        items.append(BackupInfo(p, stamp, max(1, p.stat().st_size // 1024)))
    return items


def restore_backup(store: ProfileStore, name: str, backup: Path) -> Profile:
    """Put the settings and config files back. Keeps this profile's name and install folder."""
    profile = store.load(name)
    root = (profile.install_dir / "dod").resolve()
    try:
        with zipfile.ZipFile(backup) as z:
            saved = json.loads(z.read(PROFILE_ENTRY))
            for info in z.infolist():
                if info.is_dir() or not info.filename.startswith("dod/"):
                    continue
                out = (profile.install_dir / info.filename).resolve()
                if root not in out.parents:
                    raise BackupError(f"Unsafe path in backup: {info.filename}")
                if info.filename == "dod/cfg/server.cfg":
                    continue  # regenerated from the profile (with the password) on every start
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(z.read(info))
    except (OSError, zipfile.BadZipFile, KeyError, json.JSONDecodeError) as e:
        raise BackupError(f"Could not read that backup: {e}") from e
    saved.update(
        name=profile.name, install_dir=str(profile.install_dir), rcon_secret=profile.rcon_secret
    )
    try:
        restored = Profile.model_validate(saved)
    except ValueError as e:
        raise BackupError(f"The backup's settings are not valid: {e}") from e
    store.save(restored)
    return restored


__all__ = [
    "BackupError", "BackupInfo", "ProfileError", "backups_dir", "create_backup", "list_backups",
    "restore_backup",
]  # fmt: skip
