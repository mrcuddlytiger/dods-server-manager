"""Server profiles: versioned JSON validated by pydantic, stored in the app config directory."""

import json
import re
import secrets
from pathlib import Path
from typing import Any, Literal

import keyring
import platformdirs
from pydantic import BaseModel, Field, ValidationError, field_validator

CURRENT_VERSION = 3
KEYRING_SERVICE = "dodsm"
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")
MAP_RE = re.compile(r"^[A-Za-z0-9_]+$")


class ProfileError(Exception):
    """User-facing profile problem."""


class AddonSpec(BaseModel):
    name: Literal["metamod", "sourcemod", "rcbot2"]
    version: str = "pinned"
    bots: int = Field(0, ge=0, le=32)
    supermode: bool = False  # RCBot2 'much higher skill and reactions' (rcbot_supermode)
    settings: dict[str, str] = Field(default_factory=dict)  # saved RCBot2 cvars (see bots.py)

    @field_validator("settings")
    @classmethod
    def _settings(cls, v: dict[str, str]) -> dict[str, str]:
        for key, val in v.items():  # these end up as lines in RCBot2's config.ini
            if not re.fullmatch(r"rcbot_[a-z0-9_]+", key) or not re.fullmatch(
                r"[0-9.\-]{1,8}", val
            ):
                raise ValueError(f"bad bot setting {key!r}")
        return v


class RestartPolicy(BaseModel):
    auto_on_crash: bool = True
    daily_at: str | None = Field(None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")


class Profile(BaseModel):
    version: int = CURRENT_VERSION
    name: str
    install_dir: Path
    game_port: int = Field(27015, ge=1024, le=65535)
    bind_ip: str | None = None
    lan_only: bool = True
    max_players: int = Field(24, ge=1, le=32)
    start_map: str = "dod_avalanche"
    mapcycle: list[str] = Field(default_factory=lambda: ["dod_avalanche"])
    hostname: str = "DoD:S Server"
    motd: str = ""
    rcon_secret: str | None = None  # keychain reference, never the password itself
    addons: list[AddonSpec] = Field(default_factory=list)
    restart: RestartPolicy = Field(default_factory=RestartPolicy)
    extra_cfg: str = ""
    extra_args: list[str] = Field(default_factory=list)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        if not NAME_RE.match(v):
            raise ValueError("use letters, digits, '-' and '_' only (max 48 characters)")
        return v

    @field_validator("start_map")
    @classmethod
    def _start_map(cls, v: str) -> str:
        if not MAP_RE.match(v):
            raise ValueError("map names use letters, digits and '_' only")
        return v

    @field_validator("mapcycle")
    @classmethod
    def _mapcycle(cls, v: list[str]) -> list[str]:
        for m in v:
            if not MAP_RE.match(m):
                raise ValueError(f"bad map name: {m!r}")
        return v

    @field_validator("hostname")
    @classmethod
    def _hostname(cls, v: str) -> str:
        if any(c in v for c in '"\n\r;'):
            raise ValueError("hostname may not contain quotes, semicolons or line breaks")
        return v

    @field_validator("rcon_secret")
    @classmethod
    def _rcon(cls, v: str | None) -> str | None:
        if v is not None and not v.startswith("keyring:"):
            raise ValueError("rcon_secret must be a keychain reference like 'keyring:dodsm/name'")
        return v

    @field_validator("extra_args")
    @classmethod
    def _args(cls, v: list[str]) -> list[str]:
        if any("\n" in a or "\r" in a for a in v):
            raise ValueError("launch arguments may not contain line breaks")
        return v


def migrate(data: dict[str, Any]) -> dict[str, Any]:
    """Upgrade raw profile data to CURRENT_VERSION. Add a step here for every version bump."""
    version = data.get("version", 1)
    if not isinstance(version, int) or version < 1:
        raise ProfileError(f"Invalid profile version: {version!r}")
    if version > CURRENT_VERSION:
        raise ProfileError(
            f"Profile version {version} is newer than this app supports ({CURRENT_VERSION})."
        )
    if version == 1:
        # v2: RCBot2 'difficulty' (0-4, never had an effect) became the 'supermode' switch.
        for addon in data.get("addons", []):
            if isinstance(addon, dict):
                addon["supermode"] = addon.pop("difficulty", 0) >= 4
        data["version"] = version = 2
    if version == 2:
        # v3: RCBot2 add-on entries gained a 'settings' dict (defaults to empty).
        for addon in data.get("addons", []):
            if isinstance(addon, dict):
                addon.setdefault("settings", {})
        data["version"] = version = 3
    return data


def default_profiles_dir() -> Path:
    return Path(platformdirs.user_config_dir("dodsm", appauthor=False)) / "profiles"


class ProfileStore:
    def __init__(self, directory: Path | None = None) -> None:
        self.dir = directory or default_profiles_dir()

    def _path(self, name: str) -> Path:
        if not NAME_RE.match(name):
            raise ProfileError(f"Invalid profile name: {name!r}")
        return self.dir / f"{name}.json"

    def list(self) -> list[str]:
        if not self.dir.exists():
            return []
        return sorted(p.stem for p in self.dir.glob("*.json"))

    def exists(self, name: str) -> bool:
        return self._path(name).exists()

    def load(self, name: str) -> Profile:
        path = self._path(name)
        if not path.exists():
            raise ProfileError(f"No profile named '{name}'.")
        try:
            data = migrate(json.loads(path.read_text(encoding="utf-8")))
            return Profile.model_validate(data)
        except json.JSONDecodeError as e:
            raise ProfileError(f"Profile '{name}' is not valid JSON: {e}") from e
        except ValidationError as e:
            raise ProfileError(f"Profile '{name}' is invalid:\n{e}") from e

    def save(self, profile: Profile) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        path = self._path(profile.name)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(profile.model_dump_json(indent=2) + "\n", encoding="utf-8")
        tmp.replace(path)

    def create(self, profile: Profile) -> Profile:
        if self.exists(profile.name):
            raise ProfileError(f"Profile '{profile.name}' already exists.")
        self.save(profile)
        return profile

    def update(self, name: str, **changes: Any) -> Profile:
        current = self.load(name)
        if "name" in changes and changes["name"] != name:
            raise ProfileError("Use copy to make a profile with another name.")
        try:
            updated = Profile.model_validate({**current.model_dump(), **changes})
        except ValidationError as e:
            raise ProfileError(str(e)) from e
        self.save(updated)
        return updated

    def copy(self, name: str, new_name: str, install_dir: Path) -> Profile:
        """Copy settings to a new profile. It needs its own folder and gets no RCON secret."""
        src = self.load(name)
        if self.exists(new_name):
            raise ProfileError(f"Profile '{new_name}' already exists.")
        if install_dir.resolve() == src.install_dir.resolve():
            raise ProfileError("The copy needs its own install folder.")
        try:
            new = src.model_copy(
                update={"name": new_name, "install_dir": install_dir, "rcon_secret": None}
            )
            new = Profile.model_validate(new.model_dump())
        except ValidationError as e:
            raise ProfileError(str(e)) from e
        self.save(new)
        return new

    def ensure_rcon(self, profile: Profile) -> Profile:
        """Give the profile a random RCON password in the keychain if it has none."""
        if profile.rcon_secret and get_rcon_password(profile):
            return profile
        ref = set_rcon_password(profile, secrets.token_urlsafe(18))
        return self.update(profile.name, rcon_secret=ref)

    def delete(self, name: str) -> None:
        path = self._path(name)
        if not path.exists():
            raise ProfileError(f"No profile named '{name}'.")
        profile = self.load(name)
        path.unlink()
        if profile.rcon_secret:
            delete_rcon_password(profile)


def _keyring_user(profile: Profile) -> str:
    return profile.name


def set_rcon_password(profile: Profile, password: str) -> str:
    """Store the password in the OS keychain and return the reference for the profile."""
    keyring.set_password(KEYRING_SERVICE, _keyring_user(profile), password)
    return f"keyring:{KEYRING_SERVICE}/{profile.name}"


def get_rcon_password(profile: Profile) -> str | None:
    if not profile.rcon_secret:
        return None
    return keyring.get_password(KEYRING_SERVICE, _keyring_user(profile))


def delete_rcon_password(profile: Profile) -> None:
    try:
        keyring.delete_password(KEYRING_SERVICE, _keyring_user(profile))
    except keyring.errors.PasswordDeleteError:
        pass
