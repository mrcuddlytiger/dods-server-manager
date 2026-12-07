"""Windows Firewall rule for a server's game port, limited to the local subnet.

Adding or removing a rule needs administrator rights, so the change runs through one Windows
permission (UAC) prompt, using a netsh script file made only from validated values. Nothing here
is applied without the user pressing a button.
"""

import ctypes
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path

from dodsm.services.netinfo import is_private, lan_interfaces
from dodsm.services.profiles import Profile
from dodsm.services.winproc import NO_WINDOW

PROTOCOLS = ("UDP", "TCP")


class FirewallError(Exception):
    """User-facing firewall problem."""


def rule_name(profile: Profile, protocol: str) -> str:
    return f"dodsm-{profile.name}-{protocol.lower()}"  # name is validated: letters, digits, - _


def add_script(profile: Profile) -> str:
    """netsh script lines that allow the game port from the local subnet only."""
    lines = []
    for proto in PROTOCOLS:
        lines.append(
            f"advfirewall firewall add rule name={rule_name(profile, proto)} dir=in action=allow "
            f"protocol={proto} localport={int(profile.game_port)} remoteip=LocalSubnet profile=any"
        )
    return "\n".join(lines) + "\n"


def delete_script(profile: Profile) -> str:
    return (
        "\n".join(
            f"advfirewall firewall delete rule name={rule_name(profile, p)}" for p in PROTOCOLS
        )
        + "\n"
    )


def rule_exists(profile: Profile, run: Callable = subprocess.run) -> bool | None:
    """True/False, or None if the firewall could not be queried. Needs no administrator rights."""
    try:
        for proto in PROTOCOLS:
            cmd = ["netsh", "advfirewall", "firewall", "show", "rule"]
            cmd.append(f"name={rule_name(profile, proto)}")
            out = run(
                cmd, capture_output=True, text=True, timeout=15, check=False,
                creationflags=NO_WINDOW,
            )  # fmt: skip
            if out.returncode != 0 or "No rules match" in out.stdout:
                return False
        return True
    except (OSError, subprocess.TimeoutExpired):
        return None


def run_elevated_netsh_script(script: str) -> int:
    """Run `netsh -f <script>` with administrator rights (one UAC prompt). Returns its exit code."""
    with tempfile.TemporaryDirectory(prefix="dodsm-fw-") as tmp:
        path = Path(tmp) / "rule.netsh"
        path.write_text(script, encoding="ascii")

        class ShellExecuteInfo(ctypes.Structure):
            _fields_ = [
                ("cbSize", ctypes.c_ulong), ("fMask", ctypes.c_ulong), ("hwnd", ctypes.c_void_p),
                ("lpVerb", ctypes.c_wchar_p), ("lpFile", ctypes.c_wchar_p),
                ("lpParameters", ctypes.c_wchar_p), ("lpDirectory", ctypes.c_wchar_p),
                ("nShow", ctypes.c_int), ("hInstApp", ctypes.c_void_p),
                ("lpIDList", ctypes.c_void_p), ("lpClass", ctypes.c_wchar_p),
                ("hkeyClass", ctypes.c_void_p), ("dwHotKey", ctypes.c_ulong),
                ("hIcon", ctypes.c_void_p), ("hProcess", ctypes.c_void_p),
            ]  # fmt: skip

        info = ShellExecuteInfo()
        info.cbSize = ctypes.sizeof(info)
        info.fMask = 0x40  # SEE_MASK_NOCLOSEPROCESS
        info.lpVerb = "runas"
        info.lpFile = "netsh.exe"
        info.lpParameters = subprocess.list2cmdline(["-f", str(path)])
        info.nShow = 0  # hidden
        if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(info)):
            raise FirewallError("The permission prompt was cancelled or could not be shown.")
        ctypes.windll.kernel32.WaitForSingleObject(info.hProcess, 30000)
        code = ctypes.c_ulong(1)
        ctypes.windll.kernel32.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(info.hProcess)
        return code.value


def apply_rule(profile: Profile, elevate: Callable[[str], int] = run_elevated_netsh_script) -> None:
    if rule_exists(profile):
        delete_rule(profile, elevate)  # replace, e.g. after a port change
    if elevate(add_script(profile)) != 0:
        raise FirewallError("Windows could not add the firewall rule.")


def delete_rule(
    profile: Profile, elevate: Callable[[str], int] = run_elevated_netsh_script
) -> None:
    if elevate(delete_script(profile)) != 0:
        raise FirewallError("Windows could not remove the firewall rule.")


def exposure_warnings(profile: Profile) -> list[str]:
    """Plain-language warnings when the server may be reachable beyond the home network."""
    warnings = []
    if not profile.lan_only:
        warnings.append(
            "LAN only is off: the server may appear in the public server list, and anyone who can "
            "reach this PC's port 27015 (for example through router port forwarding) can join."
        )
    if profile.bind_ip and not is_private(profile.bind_ip):
        warnings.append(
            f"The server is bound to {profile.bind_ip}, which is not a private "
            "home-network address."
        )
    elif not profile.bind_ip and any(not is_private(ip) for _, ip in lan_interfaces()):
        warnings.append(
            "This PC has a public IP address on one adapter. Pick the home-network adapter under "
            "'Bind to' so the server only listens there."
        )
    return warnings


def cleanup_on_delete(
    profile: Profile, elevate: Callable[[str], int] = run_elevated_netsh_script
) -> str:
    """Remove this profile's firewall rule when the profile is deleted. Returns a note if it
    could not be removed (the delete itself still goes ahead)."""
    if not rule_exists(profile):
        return ""
    try:
        delete_rule(profile, elevate)
    except FirewallError:
        return (
            f"The firewall rules named dodsm-{profile.name}-udp/-tcp could not be removed "
            "(permission was not given). You can delete them in Windows Defender Firewall."
        )
    return ""
