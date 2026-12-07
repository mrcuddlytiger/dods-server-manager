"""Bot controls for RCBot2: live count, kicking, behaviour settings and the bot roster.

Verified on a real server (RCBot2 v2.0-alpha9): `rcbotd config max_bots N` adds or removes bots to
match, `kickid <userid>` kicks one, and bot names/skill live in addons/rcbot2/profiles/N.ini.
A named `rcbotd addbot` is NOT used: it fails with "max_bots reached" and ignores the name.
"""

import json
import re
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path

from dodsm.services import rcon
from dodsm.services.addons import _sync_profile, installed_addons
from dodsm.services.config import game_dir, patch_rcbot_config
from dodsm.services.profiles import AddonSpec, Profile, ProfileError, ProfileStore


class BotError(Exception):
    """User-facing bot problem."""


@dataclass(frozen=True)
class Setting:
    key: str
    label: str
    help: str
    kind: str  # bool | int | float | choice
    default: str
    group: str
    lo: float = 0
    hi: float = 0
    choices: tuple[tuple[str, str], ...] = ()


def _load_settings() -> tuple[Setting, ...]:
    """Curated from `cvarlist rcbot_` on a real DoD:S server; defaults are what it reported."""
    raw = json.loads((files("dodsm") / "data" / "bot_settings.json").read_text(encoding="utf-8"))
    return tuple(
        Setting(**{**r, "choices": tuple(tuple(c) for c in r.get("choices", []))}) for r in raw
    )


SETTINGS = _load_settings()
BY_KEY = {s.key: s for s in SETTINGS}
GROUPS = ["Play style", "Skill", "Joining"]

TEAMS = (("-1", "Automatic"), ("2", "Allies"), ("3", "Axis"))
CLASSES = (
    ("-1", "Random"), ("0", "Rifleman"), ("1", "Assault"), ("2", "Support"),
    ("3", "Sniper"), ("4", "Machine gunner"), ("5", "Rocket"),
)  # fmt: skip


def rcbot_spec(profile: Profile):
    return next((a for a in profile.addons if a.name == "rcbot2"), None)


def adopt_installed(profile: Profile, store: ProfileStore) -> Profile:
    """If the bots are on disk but this profile does not know (for example another profile
    shares the folder), add them to the profile using the count already in RCBot2's config."""
    if rcbot_spec(profile) is not None or "rcbot2" not in installed_addons(profile):
        return profile
    ini = game_dir(profile) / "addons" / "rcbot2" / "config" / "config.ini"
    text = ini.read_text(encoding="utf-8", errors="replace") if ini.exists() else ""
    count = re.search(r"^rcbotd config max_bots\s+(-?\d+)", text, re.MULTILINE)
    hard = re.search(r"^rcbot_supermode\s+1", text, re.MULTILINE)
    bots = min(max(int(count.group(1)), 0), 32) if count else 0
    spec = AddonSpec(name="rcbot2", bots=bots, supermode=bool(hard))
    return _sync_profile(store, profile, {"rcbot2": spec})


def _need_rcbot(profile: Profile) -> None:
    if rcbot_spec(profile) is None:
        raise BotError("Install the bots (RCBot2) first.")


# --- behaviour settings ---------------------------------------------------------------------
def clean_value(setting: Setting, raw: str) -> str:
    raw = (raw or "").strip()
    if setting.kind == "bool":
        return "1" if raw in ("1", "on", "true") else "0"
    if setting.kind == "choice":
        if raw not in {v for v, _ in setting.choices}:
            raise BotError(f"{setting.label}: choose one of the listed options.")
        return raw
    try:
        num = float(raw)
    except ValueError:
        raise BotError(f"{setting.label}: enter a number.") from None
    if not setting.lo <= num <= setting.hi:
        raise BotError(f"{setting.label}: enter a number from {setting.lo:g} to {setting.hi:g}.")
    return str(int(num)) if setting.kind == "int" else f"{num:g}"


def current_settings(profile: Profile) -> dict[str, str]:
    saved = rcbot_spec(profile).settings if rcbot_spec(profile) else {}
    return {s.key: saved.get(s.key, s.default) for s in SETTINGS}


def save_settings(
    profile: Profile, store: ProfileStore, form: dict[str, str], run=rcon.run_command, live=False
) -> Profile:
    """Validate, save into the profile and config.ini; send to a running server if `live`."""
    _need_rcbot(profile)
    values = {s.key: clean_value(s, form.get(s.key, "")) for s in SETTINGS}
    return _store_settings(profile, store, values, run, live)


def reset_settings(profile, store, run=rcon.run_command, live=False) -> Profile:
    _need_rcbot(profile)
    return _store_settings(profile, store, {s.key: s.default for s in SETTINGS}, run, live)


def _store_settings(profile, store, values, run, live) -> Profile:
    specs = [
        {**a.model_dump(), "settings": {**a.settings, **values}}
        if a.name == "rcbot2"
        else a.model_dump()
        for a in profile.addons
    ]
    profile = store.update(profile.name, addons=specs)
    patch_rcbot_config(profile)
    if live:
        for key, value in values.items():
            run(profile, f"{key} {value}")
    return profile


# --- count and hard mode ----------------------------------------------------------------------
def set_count(
    profile: Profile, store: ProfileStore, count: int, hard: bool, run=rcon.run_command, live=False
) -> Profile:
    _need_rcbot(profile)
    limit = min(32, profile.max_players)
    if not 0 <= count <= limit:
        raise BotError(f"Bots: enter a number from 0 to {limit} (the max players).")
    specs = [
        {**a.model_dump(), "bots": count, "supermode": hard}
        if a.name == "rcbot2"
        else a.model_dump()
        for a in profile.addons
    ]
    profile = store.update(profile.name, addons=specs)
    patch_rcbot_config(profile)
    if live:
        run(profile, f"rcbotd config max_bots {count}")
        run(profile, f"rcbot_supermode {1 if hard else 0}")
    return profile


def remove_all_now(profile: Profile, run=rcon.run_command) -> None:
    """Kick every bot on the running server until it restarts. The saved count is untouched."""
    _need_rcbot(profile)
    run(profile, "rcbotd config max_bots 0")


# --- live bot list --------------------------------------------------------------------------
@dataclass(frozen=True)
class LiveBot:
    userid: int
    name: str
    is_bot: bool


_STATUS_ROW = re.compile(r'^#\s+(\d+)\s+"(.*)"\s+(\S+)')


def parse_status(text: str) -> list[LiveBot]:
    rows = []
    for line in text.splitlines():
        m = _STATUS_ROW.match(line.strip())
        if m:
            rows.append(LiveBot(int(m.group(1)), m.group(2), m.group(3) == "BOT"))
    return rows


def live_players(profile: Profile, run=rcon.run_command) -> list[LiveBot]:
    return parse_status(run(profile, "status"))


def kick(profile: Profile, userid: int, run=rcon.run_command) -> None:
    """Kick one bot by user id. Humans are refused. The count setting may add a replacement."""
    target = next((p for p in live_players(profile, run) if p.userid == userid), None)
    if target is None:
        raise BotError("That bot is no longer on the server.")
    if not target.is_bot:
        raise BotError("That is a human player; use the console to kick people.")
    run(profile, f"kickid {int(userid)}")


# --- roster (addons/rcbot2/profiles/N.ini) ------------------------------------------------------
@dataclass
class RosterBot:
    id: int
    name: str
    team: str
    cls: str
    aim_skill: str
    braveness: str
    sensitivity: str


def roster_dir(profile: Profile) -> Path:
    return game_dir(profile) / "addons" / "rcbot2" / "profiles"


def _read_ini(path: Path) -> dict[str, str]:
    out = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.match(r"^\s*(\w+)\s*=\s*(.*?)\s*$", line)
        if m and not line.lstrip().startswith("#"):
            out[m.group(1)] = m.group(2)
    return out


def read_roster(profile: Profile) -> list[RosterBot]:
    bots = []
    for path in roster_dir(profile).glob("*.ini"):
        if not path.stem.isdigit():
            continue
        d = _read_ini(path)
        bots.append(RosterBot(
            int(path.stem), d.get("name", "?"), d.get("team", "-1"), d.get("class", "-1"),
            d.get("aim_skill", "50"), d.get("braveness", "50"), d.get("sensitivity", "10"),
        ))  # fmt: skip
    return sorted(bots, key=lambda b: b.id)


def _clean_roster_fields(form: dict[str, str]) -> dict[str, str]:
    name = " ".join((form.get("name") or "").split())
    if not name or len(name) > 31 or any(c in name for c in '"\\'):
        raise BotError("Name: 1 to 31 characters, without quote marks or backslashes.")
    out = {"name": name}
    for key, lo, hi in (("aim_skill", 0, 100), ("braveness", 0, 100), ("sensitivity", 1, 20)):
        try:
            n = int(form.get(key, ""))
        except ValueError:
            raise BotError(f"{key.replace('_', ' ').capitalize()}: enter a whole number.") from None
        if not lo <= n <= hi:
            raise BotError(
                f"{key.replace('_', ' ').capitalize()}: enter a number from {lo} to {hi}."
            )
        out[key] = str(n)
    if form.get("team") not in {v for v, _ in TEAMS}:
        raise BotError("Team: choose Automatic, Allies or Axis.")
    if form.get("class") not in {v for v, _ in CLASSES}:
        raise BotError("Class: choose one of the listed classes.")
    out["team"], out["class"] = form["team"], form["class"]
    return out


def _write_ini(path: Path, fields: dict[str, str]) -> None:
    text = path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""
    for key, value in fields.items():
        text, n = re.subn(rf"^[ \t]*{key}[ \t]*=.*$", f"{key} = {value}", text, flags=re.MULTILINE)
        if n == 0:
            text += ("" if text.endswith("\n") or not text else "\n") + f"{key} = {value}\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def _roster_path(profile: Profile, bot_id: int) -> Path:
    _need_rcbot(profile)
    if not roster_dir(profile).is_dir():
        raise BotError("The bot roster folder is missing. Reinstall the bots (RCBot2).")
    return roster_dir(profile) / f"{int(bot_id)}.ini"


def save_roster_bot(profile: Profile, bot_id: int, form: dict[str, str]) -> None:
    path = _roster_path(profile, bot_id)
    if not path.exists():
        raise BotError("That roster entry no longer exists.")
    _write_ini(path, _clean_roster_fields(form))


def add_roster_bot(profile: Profile, form: dict[str, str]) -> int:
    fields = _clean_roster_fields(form)
    existing = [b.id for b in read_roster(profile)]
    new_id = max(existing, default=0) + 1
    path = _roster_path(profile, new_id)
    _write_ini(path, {**fields, "visionticks_clients": "4", "visionticks": "65", "pathticks": "70"})
    return new_id


def delete_roster_bot(profile: Profile, bot_id: int) -> None:
    path = _roster_path(profile, bot_id)
    if len(read_roster(profile)) <= 1:
        raise BotError("Keep at least one bot in the roster.")
    path.unlink(missing_ok=True)


__all__ = [
    "BY_KEY", "CLASSES", "GROUPS", "SETTINGS", "TEAMS", "BotError", "LiveBot", "ProfileError",
    "RosterBot", "add_roster_bot", "current_settings", "delete_roster_bot", "kick",
    "live_players", "parse_status", "read_roster", "remove_all_now", "reset_settings",
    "save_roster_bot", "save_settings", "set_count",
]  # fmt: skip
