import socket
import struct
import threading

import pytest

from dodsm.services.rcon import (
    RconClient,
    RconError,
    decode_packet,
    encode_packet,
    rcon_quit,
)


class StubServer:
    """Minimal srcds-like RCON server. Long replies are split into several packets."""

    def __init__(self, password="pw", chunk=10, replies=None):
        self.password, self.chunk = password, chunk
        self.replies = replies or {"status": "x" * 35}
        self.commands: list[str] = []
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(1)
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _read(self, conn):
        head = b""
        while len(head) < 4:
            c = conn.recv(4 - len(head))
            if not c:
                return None
            head += c
        (size,) = struct.unpack("<i", head)
        data = b""
        while len(data) < size:
            data += conn.recv(size - len(data))
        return decode_packet(data)

    def _serve(self):
        conn, _ = self.sock.accept()
        with conn:
            while (pkt := self._read(conn)) is not None:
                pid, ptype, body = pkt
                if ptype == 3:
                    conn.sendall(encode_packet(pid, 0, ""))
                    ok = body == self.password
                    conn.sendall(encode_packet(pid if ok else -1, 2, ""))
                elif ptype == 2:
                    self.commands.append(body)
                    reply = self.replies.get(body, "")
                    for i in range(0, max(len(reply), 1), self.chunk):
                        conn.sendall(encode_packet(pid, 0, reply[i : i + self.chunk]))
                    if body == "quit":
                        return
                elif ptype == 0:  # the end-of-reply marker
                    conn.sendall(encode_packet(pid, 0, ""))


def test_packet_roundtrip():
    raw = encode_packet(7, 2, "status")
    (size,) = struct.unpack("<i", raw[:4])
    assert size == len(raw) - 4
    assert decode_packet(raw[4:]) == (7, 2, "status")


def test_command_joins_multi_packet_reply():
    srv = StubServer(chunk=10)
    with RconClient("127.0.0.1", srv.port, "pw") as c:
        assert c.command("status") == "x" * 35
        assert c.command("nothing") == ""
    assert srv.commands == ["status", "nothing"]


def test_wrong_password():
    srv = StubServer()
    with pytest.raises(RconError, match="password rejected"):
        RconClient("127.0.0.1", srv.port, "bad").connect()


def test_unreachable():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    with pytest.raises(RconError, match="Cannot reach"):
        RconClient("127.0.0.1", port, "pw", timeout=0.5).connect()


def test_rcon_quit_without_password_is_false(tmp_path):
    from dodsm.services.profiles import Profile

    assert rcon_quit(Profile(name="a", install_dir=tmp_path)) is False
