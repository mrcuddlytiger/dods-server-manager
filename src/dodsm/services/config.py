"""Write server.cfg, mapcycle.txt, motd and build the srcds launch line from a Profile."""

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
    for addon in profile.addons:
        if addon.name == "rcbot2" and addon.bots > 0:
            lines.append(f"rcbotd config max_bots {addon.bots}")
            lines.append(f"rcbotd config bot_difficulty {addon.difficulty}")
            lines.append(f"rcbotd addbot {addon.bots}")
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
        game_dir(profile) / "mapcycle.txt": "\n".join(profile.mapcycle) + "\n",
        game_dir(profile) / "motd.txt": (profile.motd or profile.hostname) + "\n",
    }
    for path, text in files.items():
        path.write_text(text, encoding="utf-8", newline="\n")
        written.append(path)
    return written
