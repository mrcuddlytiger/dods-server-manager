import socket
from pathlib import Path

import psutil
import pytest

from dodsm.services.process import (
    ProcessError,
    ProcessManager,
    Supervisor,
    port_conflicts,
    python_fake_command,
    rotate_log,
)
from dodsm.services.profiles import Profile, ProfileStore


def free_udp_port() -> int:
    """A port free for both UDP and TCP (srcds uses both)."""
    for _ in range(50):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as u:
            u.bind(("0.0.0.0", 0))
            port = u.getsockname()[1]
        if not port_conflicts(port, None):
            return port
    raise RuntimeError("no free port")


@pytest.fixture
def env(tmp_path):
    store = ProfileStore(tmp_path / "p")
    mgr = ProcessManager(tmp_path / "data", command_for=python_fake_command)
    made: list[Profile] = []

    def make(name: str, port: int | None = None, **kw) -> Profile:
        p = Profile(name=name, install_dir=tmp_path / name, game_port=port or free_udp_port(), **kw)
        store.create(p)
        made.append(p)
        return p

    yield store, mgr, make
    for p in made:  # never leave fake servers behind
        mgr.stop(p, graceful_wait=0.1)


def test_start_stop(env):
    _, mgr, make = env
    p = make("a")
    st = mgr.start(p)
    assert st.running and psutil.pid_exists(st.pid)
    assert (p.install_dir / "dod/cfg/server.cfg").exists()  # config written on start
    with pytest.raises(ProcessError, match="already running"):
        mgr.start(p)
    st = mgr.stop(p)
    assert not st.running and not st.desired


def test_two_servers_side_by_side_and_port_clash(env):
    store, mgr, make = env
    a, b = make("a"), make("b")
    mgr.start(a, [a, b])
    mgr.start(b, [a, b])
    assert mgr.status("a").running and mgr.status("b").running
    mgr.stop(b)
    clash = make("c", port=a.game_port)
    with pytest.raises(ProcessError, match="used by the running server 'a'"):
        mgr.start(clash, [a, clash])


def test_port_in_use_by_other_program(env):
    _, mgr, make = env
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("0.0.0.0", 0))
        port = s.getsockname()[1]
        assert "UDP" in port_conflicts(port, None)
        p = make("x", port=port)
        with pytest.raises(ProcessError, match="already in use"):
            mgr.start(p)


def test_killed_server_is_restarted_by_supervisor(env):
    store, mgr, make = env
    p = make("a")
    old = mgr.start(p).pid
    psutil.Process(old).kill()
    psutil.Process(old).wait(5)
    assert not mgr.status("a").running
    sup = Supervisor(mgr, store)
    sup.tick()
    new = mgr.status("a")
    assert new.running and new.pid != old
    assert any("restarting" in e for e in sup.events)


def test_deliberate_stop_is_not_restarted(env):
    store, mgr, make = env
    p = make("a")
    mgr.start(p)
    mgr.stop(p)
    Supervisor(mgr, store).tick()
    assert not mgr.status("a").running


def test_auto_restart_off_is_respected(env):
    store, mgr, make = env
    p = make("a", restart={"auto_on_crash": False})
    pid = mgr.start(p).pid
    psutil.Process(pid).kill()
    psutil.Process(pid).wait(5)
    Supervisor(mgr, store).tick()
    assert not mgr.status("a").running


def test_crash_loop_gives_up(env):
    store, mgr, make = env
    p = make("a")
    mgr.start(p)
    sup = Supervisor(mgr, store, max_restarts=2)
    for _ in range(3):
        pid = mgr.status("a").pid
        if pid:
            psutil.Process(pid).kill()
            psutil.Process(pid).wait(5)
        sup.tick()
    st = mgr.status("a")
    assert not st.running and not st.desired and "Stopped restarting" in st.note


def test_graceful_hook_runs_first_and_failure_does_not_block(env, tmp_path):
    _, mgr, make = env
    p = make("a")
    calls = []

    def boom(profile):
        calls.append(profile.name)
        raise RuntimeError("rcon down")

    mgr.graceful_quit = boom
    mgr.start(p)
    assert not mgr.stop(p).running
    assert calls == ["a"]


def test_log_rotation(tmp_path):
    log = tmp_path / "server.log"
    for i in range(7):
        log.write_text(f"run {i}")
        rotate_log(log, keep=3)
    assert not log.exists()
    assert (tmp_path / "server.log.1").read_text() == "run 6"
    assert (tmp_path / "server.log.2").read_text() == "run 5"
    assert not (tmp_path / "server.log.3").exists()


def test_missing_srcds_is_a_clear_error(tmp_path):
    mgr = ProcessManager(tmp_path / "data")  # real launch_command, nothing installed
    p = Profile(name="x", install_dir=Path(tmp_path / "x"), game_port=free_udp_port())
    with pytest.raises(ProcessError, match="install first"):
        mgr.start(p)
