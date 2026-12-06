"""Install, update and validate the DoD:S dedicated server (app 232290)."""

from pathlib import Path

from dodsm.services.steamcmd import (
    DODS_APP_ID,
    InstallError,
    Progress,
    default_steamcmd_dir,
    ensure_steamcmd,
    free_space_gb,
    run_steamcmd,
)

MIN_FREE_GB = 10.0  # DoD:S server is a few GB; leave headroom
SUCCESS_MARKER = f"Success! App '{DODS_APP_ID}' fully installed"


def find_srcds(install_dir: Path) -> Path | None:
    for name in ("srcds.exe", "srcds_win64.exe"):
        p = install_dir / name
        if p.exists():
            return p
    return None


def install_server(
    install_dir: Path,
    progress: Progress = lambda _: None,
    steamcmd_dir: Path | None = None,
) -> Path:
    """Install (or update/validate) the server into install_dir. Returns the srcds path."""
    install_dir = install_dir.resolve()
    if " " in str(install_dir):
        progress("Warning: the folder path contains spaces; some tools dislike that.")
    if "onedrive" in str(install_dir).lower():
        progress("Warning: this folder is inside OneDrive; syncing a game server is slow.")
    free = free_space_gb(install_dir)
    if free < MIN_FREE_GB:
        raise InstallError(f"Only {free:.1f} GB free; at least {MIN_FREE_GB:.0f} GB is needed.")
    install_dir.mkdir(parents=True, exist_ok=True)

    exe = ensure_steamcmd(steamcmd_dir or default_steamcmd_dir(), progress)
    progress(f"Installing DoD:S dedicated server (app {DODS_APP_ID}) into {install_dir}")
    args = [
        "+force_install_dir", str(install_dir),
        "+login", "anonymous",
        "+app_update", DODS_APP_ID, "validate",
        "+quit",
    ]  # fmt: skip
    ok = False
    errors: list[str] = []
    # A fresh SteamCMD often fails the first app_update ("Missing configuration") because it has
    # not fetched app info yet; a second attempt succeeds.
    for attempt in (1, 2):
        errors = []
        for line in run_steamcmd(exe, args):
            progress(line)
            if SUCCESS_MARKER in line:
                ok = True
            if "ERROR!" in line:
                errors.append(line)
        if ok:
            break
        if attempt == 1:
            progress("Install did not finish; retrying once...")
    if not ok:
        raise InstallError(explain_failure(errors))
    srcds = find_srcds(install_dir)
    if srcds is None:
        raise InstallError("SteamCMD reported success but srcds.exe was not found.")
    progress(f"Done. Server executable: {srcds}")
    return srcds


def explain_failure(errors: list[str]) -> str:
    text = " ".join(errors).lower()
    if "disk space" in text:
        hint = "Not enough disk space on that drive."
    elif "no connection" in text or "timeout" in text:
        hint = "Steam could not be reached. Check your connection, firewall and antivirus."
    elif "access" in text or "in use" in text:
        hint = "The folder is in use or not writable. Close any running server and try again."
    else:
        hint = "Run the install again; SteamCMD often succeeds on a retry."
    detail = f" SteamCMD said: {errors[-1]}" if errors else ""
    return f"The server install did not finish. {hint}{detail}"
