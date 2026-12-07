"""Maps: list what the server can load, add custom .bsp files, check the map cycle."""

import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from dodsm.services.profiles import Profile

STOCK_MAPS = [
    "dod_anzio",
    "dod_argentan",
    "dod_avalanche",
    "dod_colmar",
    "dod_donner",
    "dod_flash",
    "dod_jagd",
    "dod_kalt",
    "dod_palermo",
]  # fmt: skip  (the maps a fresh DoD:S dedicated server can load, checked with `maps *`)
NAME_RE = re.compile(r"^[A-Za-z0-9_]{1,60}$")
BSP_MAGIC = b"VBSP"


class MapError(Exception):
    """User-facing map problem."""


@dataclass(frozen=True)
class MapInfo:
    name: str
    size_mb: float
    custom: bool


def maps_dir(profile: Profile) -> Path:
    return profile.install_dir / "dod" / "maps"


def list_maps(profile: Profile) -> list[MapInfo]:
    d = maps_dir(profile)
    if not d.is_dir():
        return []
    return [
        MapInfo(p.stem, round(p.stat().st_size / 1e6, 1), p.stem not in STOCK_MAPS)
        for p in sorted(d.glob("*.bsp"))
    ]


def add_map(profile: Profile, source: Path, overwrite: bool = False) -> Path:
    """Copy a custom map into the server's maps folder after checking it looks like a map."""
    if source.suffix.lower() != ".bsp":
        raise MapError("Map files end in .bsp.")
    if not NAME_RE.match(source.stem):
        raise MapError("The map name may only use letters, digits and '_' (rename the file).")
    if not source.is_file():
        raise MapError(f"File not found: {source}")
    with source.open("rb") as f:
        if f.read(4) != BSP_MAGIC:
            raise MapError("That file is not a Source engine map (it does not start with VBSP).")
    if not maps_dir(profile).parent.is_dir():
        raise MapError("Install the server first; its 'dod' folder does not exist yet.")
    target = maps_dir(profile) / f"{source.stem}.bsp"
    if target.exists() and not overwrite:
        raise MapError(f"A map named {source.stem} already exists.")
    maps_dir(profile).mkdir(exist_ok=True)
    return Path(shutil.copy2(source, target))


def remove_custom_map(profile: Profile, name: str) -> None:
    if name in STOCK_MAPS:
        raise MapError("Stock maps cannot be removed.")
    path = maps_dir(profile) / f"{name}.bsp"
    if not path.is_file():
        raise MapError(f"No map named {name}.")
    path.unlink()


def mapcycle_problems(profile: Profile) -> list[str]:
    """Plain-language problems with the start map and map cycle (empty if not installed yet)."""
    have = {m.name for m in list_maps(profile)}
    if not have:
        return []
    problems = []
    if profile.start_map not in have:
        problems.append(f"Start map {profile.start_map} is not installed.")
    for m in profile.mapcycle:
        if m not in have:
            problems.append(f"Map cycle entry {m} is not installed.")
    return problems
