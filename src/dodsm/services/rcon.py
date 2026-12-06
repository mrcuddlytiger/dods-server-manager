"""Source RCON client (own implementation; the PyPI `rcon` package is GPL and not allowed).

Packet: int32 size | int32 id | int32 type | body NUL | NUL   (little endian; size excludes itself)
"""

import socket
import struct

from dodsm.services.netinfo import server_host
from dodsm.services.profiles import Profile, get_rcon_password

SERVERDATA_RESPONSE_VALUE = 0
SERVERDATA_EXECCOMMAND = 2
SERVERDATA_AUTH_RESPONSE = 2
SERVERDATA_AUTH = 3
MAX_PACKET = 4096 + 16


class RconError(Exception):
    """User-facing RCON problem (cannot connect, bad password, dropped connection)."""


def encode_packet(packet_id: int, ptype: int, body: str) -> bytes:
    payload = struct.pack("<ii", packet_id, ptype) + body.encode("utf-8") + b"\x00\x00"
    return struct.pack("<i", len(payload)) + payload


def decode_packet(data: bytes) -> tuple[int, int, str]:
    """Decode one packet's bytes (without the size prefix): (id, type, body)."""
    if len(data) < 10:
        raise RconError("Malformed RCON packet.")
    packet_id, ptype = struct.unpack("<ii", data[:8])
    return packet_id, ptype, data[8:-2].decode("utf-8", errors="replace")


class RconClient:
    def __init__(self, host: str, port: int, password: str, timeout: float = 5.0) -> None:
        self.host, self.port, self.password, self.timeout = host, port, password, timeout
        self._sock: socket.socket | None = None
        self._next_id = 1

    def __enter__(self) -> "RconClient":
        self.connect()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def connect(self) -> None:
        try:
            self._sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        except OSError as e:
            raise RconError(
                f"Cannot reach RCON at {self.host}:{self.port} ({e}). Is the server running?"
            ) from e
        auth_id = self._new_id()
        self._send(auth_id, SERVERDATA_AUTH, self.password)
        # srcds sends an empty RESPONSE_VALUE first, then the AUTH_RESPONSE.
        for _ in range(3):
            pid, ptype, _ = self._recv()
            if ptype == SERVERDATA_AUTH_RESPONSE:
                if pid == -1:
                    self.close()
                    raise RconError("RCON password rejected by the server.")
                return
        self.close()
        raise RconError("The server did not answer the RCON login.")

    def close(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            finally:
                self._sock = None

    def command(self, text: str) -> str:
        """Run a console command and return the full reply, even when split over packets."""
        cmd_id, marker_id = self._new_id(), self._new_id()
        self._send(cmd_id, SERVERDATA_EXECCOMMAND, text)
        # An empty RESPONSE_VALUE sent right after the command comes back after the whole reply,
        # which tells us the multi-packet reply is complete.
        self._send(marker_id, SERVERDATA_RESPONSE_VALUE, "")
        parts: list[str] = []
        while True:
            pid, ptype, body = self._recv()
            if pid == marker_id:
                break
            if pid == cmd_id and ptype == SERVERDATA_RESPONSE_VALUE:
                parts.append(body)
        return "".join(parts)

    # --- wire ------------------------------------------------------------------------
    def _new_id(self) -> int:
        self._next_id += 1
        return self._next_id

    def _send(self, packet_id: int, ptype: int, body: str) -> None:
        if self._sock is None:
            raise RconError("Not connected.")
        try:
            self._sock.sendall(encode_packet(packet_id, ptype, body))
        except OSError as e:
            raise RconError(f"RCON connection lost: {e}") from e

    def _recv_exact(self, n: int) -> bytes:
        assert self._sock is not None
        buf = b""
        while len(buf) < n:
            try:
                chunk = self._sock.recv(n - len(buf))
            except OSError as e:
                raise RconError(f"RCON connection lost: {e}") from e
            if not chunk:
                raise RconError("RCON connection closed by the server.")
            buf += chunk
        return buf

    def _recv(self) -> tuple[int, int, str]:
        (size,) = struct.unpack("<i", self._recv_exact(4))
        if size < 10 or size > MAX_PACKET:
            raise RconError(f"Bad RCON packet size {size}.")
        return decode_packet(self._recv_exact(size))


def client_for(profile: Profile, timeout: float = 5.0) -> RconClient:
    password = get_rcon_password(profile)
    if not password:
        raise RconError(f"'{profile.name}' has no RCON password yet. Start it once to create one.")
    return RconClient(server_host(profile), profile.game_port, password, timeout)


def run_command(profile: Profile, command: str) -> str:
    with client_for(profile) as client:
        return client.command(command)


def rcon_quit(profile: Profile) -> bool:
    """Graceful stop hook for ProcessManager: ask the server to quit. False if it cannot."""
    try:
        with client_for(profile, timeout=2.0) as client:
            client._send(client._new_id(), SERVERDATA_EXECCOMMAND, "quit")
        return True
    except RconError:
        return False
