"""Which address a local srcds is reachable on."""

import socket

from dodsm.services.profiles import Profile


def local_ip() -> str | None:
    """This PC's primary LAN address (a UDP 'connect' sends nothing)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))  # TEST-NET-1, never routed
            ip = s.getsockname()[0]
        except OSError:
            return None
    return None if ip.startswith("127.") or ip == "0.0.0.0" else ip


def server_host(profile: Profile) -> str:
    """srcds binds RCON and queries to the LAN adapter unless -ip is given, not to 127.0.0.1."""
    return profile.bind_ip or local_ip() or "127.0.0.1"
