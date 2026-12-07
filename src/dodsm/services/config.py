"""Write server.cfg, mapcycle.txt, motd and build the srcds launch line from a Profile."""

import re
from pathlib import Path

from dodsm.services.install import find_srcds
from dodsm.services.profiles import Profile

BEGIN = "// --- dodsm managed (edits below this block's end marker are kept) ---"
END = "// --- end dodsm managed ---"


def game_dir(profile: Profile) -> Path:
    return profile.install_dir / "dod"


def render_server_cfg(profile: Profile, rcon_password: str | None = None) -> str:
    lines = [
        BEGIN,
        f'hostname "{profile.hostname}"',
        f"sv_lan {1 if profile.lan_only else 0}",
        "mapcyclefile mapcycle.txt",
        "motdfile motd.txt",
    ]
    if rcon_password:
        lines.append(f'rcon_password "{rcon_password}"')
    lines.append(END)
    text = "\n".join(lines) + "\n"
    if profile.extra_cfg.strip():
        text += "\n// --- extra lines from the profile ---\n" + profile.extra_cfg.rstrip() + "\n"
    return text


def launch_args(profile: Profile) -> list[str]:
    """Arguments after the executable. Two +map entries: Metamod activates after a map change."""
    args = ["-console", "-game", "dod", "-port", str(profile.game_port)]
    if profile.bind_ip:
        args += ["-ip", profile.bind_ip]
    args += ["+sv_lan", "1" if profile.lan_only else "0", "+maxplayers", str(profile.max_players)]
    args += ["+map", profile.start_map]
    if any(a.name == "metamod" for a in profile.addons):
        second = next((m for m in profile.mapcycle if m != profile.start_map), profile.start_map)
        args += ["+map", second]
    return args + list(profile.extra_args)


def launch_command(profile: Profile) -> list[str]:
    exe = find_srcds(profile.install_dir)
    if exe is None:
        raise FileNotFoundError(f"No srcds executable in {profile.install_dir}; install first.")
    return [str(exe), *launch_args(profile)]


def write_config(profile: Profile, rcon_password: str | None = None) -> list[Path]:
    """Write all managed files. Returns the paths written."""
    cfg_dir = game_dir(profile) / "cfg"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    written = []
    files = {
        cfg_dir / "server.cfg": render_server_cfg(profile, rcon_password),
        cfg_dir / "mapcycle.txt": "\n".join(profile.mapcycle) + "\n",
        cfg_dir / "motd.txt": (profile.motd or profile.hostname) + "\n",
    }
    for path, text in files.items():
        path.write_text(text, encoding="utf-8", newline="\n")
        written.append(path)
    patch_rcbot_config(profile)
    return written


def patch_rcbot_config(profile: Profile) -> Path | None:
    """Write the bot count and hard mode into RCBot2's own config.ini.

    RCBot2 runs config.ini after server.cfg, so settings in server.cfg are overridden (found on a
    real server). With the auto quota off, max_bots is the bot count; RCBot2 rejects a max that is
    not greater than min_bots, so min stays at -1.
    """
    spec = next((a for a in profile.addons if a.name == "rcbot2"), None)
    path = game_dir(profile) / "addons" / "rcbot2" / "config" / "config.ini"
    if spec is None or not path.exists():
        return None
    text = path.read_text(encoding="utf-8", errors="replace")
    wanted = {
        r"rcbotd config min_bots": "rcbotd config min_bots -1",
        r"rcbotd config max_bots": f"rcbotd config max_bots {spec.bots}",
        r"rcbot_supermode": f"rcbot_supermode {1 if spec.supermode else 0}",
    }
    for key, value in spec.settings.items():  # validated by AddonSpec
        wanted[re.escape(key)] = f"{key} {value}"
    for key, line in wanted.items():
        text, n = re.subn(rf"^{key}(?:[ \t].*)?$", line, text, flags=re.MULTILINE)
        if n == 0:
            text += f"\n{line}\n"
    path.write_text(text, encoding="utf-8", newline="\n")
    return path
