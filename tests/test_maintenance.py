import json
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import psutil
import pytest
from fastapi.testclient import TestClient

from dodsm.app import create_app
from dodsm.services import backup as B
from dodsm.services import dialogs
from dodsm.services import maps as M
from dodsm.services import updates as U
from dodsm.services.process import ProcessManager, Supervisor, python_fake_command
from dodsm.services.profiles import Profile, ProfileStore
from dodsm.web.routes import maintenance as maint_routes


def server(tmp_path, **kw):
    p = Profile(name="m1", install_dir=tmp_path / "srv", game_port=27640, **kw)
    (p.install_dir / "dod" / "maps").mkdir(parents=True)
    (p.install_dir / "dod" / "cfg").mkdir(parents=True)
    return p


def bsp(path, magic=b"VBSP"):
    path.write_bytes(magic + b"\x00" * 50)
    return path


# --- maps ---------------------------------------------------------------------------------
def test_add_and_list_maps(tmp_path):
    p = server(tmp_path)
    bsp(p.install_dir / "dod/maps/dod_flash.bsp")
    M.add_map(p, bsp(tmp_path / "dod_custom.bsp"))
    listed = {m.name: m.custom for m in M.list_maps(p)}
    assert listed == {"dod_flash": False, "dod_custom": True}
    with pytest.raises(M.MapError, match="already exists"):
        M.add_map(p, tmp_path / "dod_custom.bsp")
    M.add_map(p, tmp_path / "dod_custom.bsp", overwrite=True)


@pytest.mark.parametrize(
    "name,magic,msg",
    [
        ("x.txt", b"VBSP", ".bsp"),
        ("bad name.bsp", b"VBSP", "letters, digits"),
        ("ok.bsp", b"PK\x03\x04", "not a Source"),
    ],
)
def test_add_map_rejects_bad_files(tmp_path, name, magic, msg):
    p = server(tmp_path)
    with pytest.raises(M.MapError, match=msg):
        M.add_map(p, bsp(tmp_path / name, magic))


def test_remove_only_custom_and_cycle_problems(tmp_path):
    p = server(tmp_path, start_map="dod_flash", mapcycle=["dod_flash", "dod_ghost"])
    bsp(p.install_dir / "dod/maps/dod_flash.bsp")
    M.add_map(p, bsp(tmp_path / "dod_custom.bsp"))
    with pytest.raises(M.MapError, match="Stock"):
        M.remove_custom_map(p, "dod_flash")
    M.remove_custom_map(p, "dod_custom")
    assert M.mapcycle_problems(p) == ["Map cycle entry dod_ghost is not installed."]
    assert M.mapcycle_problems(server(tmp_path / "empty")) == []


# --- backups ------------------------------------------------------------------------------
def test_backup_has_no_password_and_restores(tmp_path):
    p = server(tmp_path, hostname="Before")
    store = ProfileStore(tmp_path / "p")
    store.create(p)
    cfg = p.install_dir / "dod/cfg"
    (cfg / "server.cfg").write_text('hostname "x"\nrcon_password "TOPSECRET"\n')
    (cfg / "autoexec.cfg").write_text("sv_gravity 700\n")
    rc = p.install_dir / "dod/addons/rcbot2/config"
    rc.mkdir(parents=True)
    (rc / "config.ini").write_text("rcbot_supermode 0\n")
    path = B.create_backup(p, tmp_path / "data")
    with zipfile.ZipFile(path) as z:
        blob = b"".join(z.read(n) for n in z.namelist())
        assert b"TOPSECRET" not in blob and "dod/addons/rcbot2/config/config.ini" in z.namelist()

    store.update("m1", hostname="After")
    (cfg / "autoexec.cfg").write_text("changed\n")
    (rc / "config.ini").unlink()
    restored = B.restore_backup(store, "m1", path)
    assert restored.hostname == "Before" and store.load("m1").hostname == "Before"
    assert (cfg / "autoexec.cfg").read_text() == "sv_gravity 700\n"
    assert (rc / "config.ini").exists()
    assert "TOPSECRET" in (cfg / "server.cfg").read_text()  # server.cfg left to be regenerated


def test_backup_prunes_and_rejects_bad_archives(tmp_path):
    p = server(tmp_path)
    store = ProfileStore(tmp_path / "p")
    store.create(p)
    for _ in range(4):
        B.create_backup(p, tmp_path / "data", keep=3)
    assert len(B.list_backups("m1", tmp_path / "data")) == 3
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("profile.json", json.dumps({"name": "m1"}))
        z.writestr("dod/../../evil.txt", "x")
    with pytest.raises(B.BackupError, match="Unsafe"):
        B.restore_backup(store, "m1", bad)
    with pytest.raises(B.BackupError, match="Could not read"):
        B.restore_backup(store, "m1", tmp_path / "missing.zip")


# --- updates ------------------------------------------------------------------------------
def test_parse_real_steamcmd_sample():
    sample = Path(__file__).with_name("steamcmd_branches_sample.txt").read_text()
    assert U.parse_public_build(sample) == "25338204"
    assert U.parse_public_build("nothing here") is None


def test_installed_build_and_availability(tmp_path):
    apps = tmp_path / "steamapps"
    apps.mkdir()
    (apps / "appmanifest_232290.acf").write_text('"AppState"\n{\n\t"buildid"\t\t"100"\n}\n')
    assert U.installed_build(tmp_path) == "100"
    assert U.installed_build(tmp_path / "nowhere") is None
    assert U.UpdateStatus("100", "101").available and not U.UpdateStatus("100", "100").available
    assert not U.UpdateStatus(None, "5").available


def test_check_update_with_fake_steamcmd(tmp_path):
    exe_dir = tmp_path / "sc"
    exe_dir.mkdir()
    (exe_dir / "steamcmd.exe").write_bytes(b"")
    sample = Path(__file__).with_name("steamcmd_branches_sample.txt").read_text().splitlines()
    assert U.latest_build(exe_dir, lambda exe, args: iter(sample)) == "25338204"
    with pytest.raises(U.InstallError):
        U.latest_build(tmp_path / "none")


# --- scheduled restart --------------------------------------------------------------------
@pytest.fixture
def sched(tmp_path):
    store = ProfileStore(tmp_path / "p")
    mgr = ProcessManager(tmp_path / "data", command_for=python_fake_command)
    p = store.create(
        Profile(
            name="m1", install_dir=tmp_path / "srv", game_port=27641, restart={"daily_at": "05:00"}
        )
    )
    yield store, mgr, p, tmp_path
    mgr.stop(p, graceful_wait=0.1)


def tomorrow_at(hour, minute):
    d = datetime.now() + timedelta(days=1)
    return d.replace(hour=hour, minute=minute, second=0, microsecond=0).timestamp()


def test_daily_restart_waits_for_players_then_restarts_with_backup(sched):
    store, mgr, p, tmp = sched
    pid = mgr.start(p).pid
    busy = SimpleNamespace(players=5, bots=2)
    sup = Supervisor(mgr, store, clock=lambda: tomorrow_at(5, 10), query=lambda prof: busy)
    sup.tick()
    assert mgr.status("m1").pid == pid  # 3 humans: wait
    sup.clock = lambda: tomorrow_at(6, 5)  # more than an hour late: restart anyway
    sup.tick()
    new = mgr.status("m1")
    assert new.running and new.pid != pid
    assert len(B.list_backups("m1", tmp / "data")) == 1
    assert any("daily restart" in e for e in sup.events)


def test_daily_restart_not_before_time_and_not_when_empty_blocks(sched):
    store, mgr, p, tmp = sched
    pid = mgr.start(p).pid
    empty = SimpleNamespace(players=2, bots=2)  # only bots
    Supervisor(mgr, store, clock=lambda: tomorrow_at(4, 0), query=lambda _: empty).tick()
    assert mgr.status("m1").pid == pid  # too early
    Supervisor(mgr, store, clock=lambda: tomorrow_at(5, 1), query=lambda _: empty).tick()
    assert mgr.status("m1").pid != pid  # only bots: restart now
    assert psutil.pid_exists(mgr.status("m1").pid)


def test_no_schedule_no_restart(tmp_path):
    store = ProfileStore(tmp_path / "p")
    mgr = ProcessManager(tmp_path / "data", command_for=python_fake_command)
    p = store.create(Profile(name="m2", install_dir=tmp_path / "s2", game_port=27642))
    try:
        pid = mgr.start(p).pid
        Supervisor(mgr, store, clock=lambda: tomorrow_at(23, 0)).tick()
        assert mgr.status("m2").pid == pid
    finally:
        mgr.stop(p, graceful_wait=0.1)


# --- pages --------------------------------------------------------------------------------
@pytest.fixture
def web(tmp_path, monkeypatch):
    store = ProfileStore(tmp_path / "p")
    mgr = ProcessManager(tmp_path / "data", command_for=python_fake_command)
    app = create_app(store, mgr)
    p = store.create(server(tmp_path))
    return TestClient(app, follow_redirects=False), app, p, tmp_path


def test_schedule_fields_saved_and_validated(web):
    c, app, p, tmp = web
    tok = app.state.token

    def form(**kw):
        base = {
            "csrf": tok, "hostname": "h", "install_dir": str(p.install_dir), "game_port": "27640",
            "bind_ip": "", "max_players": "8", "start_map": "dod_flash", "mapcycle": "dod_flash",
            "motd": "", "extra_cfg": "", "extra_args": "", "auto_on_crash": "on",
            "daily_at": "05:30",
        }  # fmt: skip
        return {**base, **kw}

    assert c.post("/profiles/m1", data=form()).status_code == 303
    saved = app.state.profiles.load("m1")
    assert saved.restart.daily_at == "05:30" and saved.restart.auto_on_crash
    assert c.post("/profiles/m1", data=form(daily_at="25:99")).status_code == 422
    c.post("/profiles/m1", data=form(daily_at="", auto_on_crash=""))
    assert app.state.profiles.load("m1").restart.daily_at is None


def test_maps_backups_updates_pages(web, monkeypatch):
    c, app, p, tmp = web
    tok = {"csrf": app.state.token}
    monkeypatch.setattr(dialogs, "pick_file", lambda *a, **k: str(bsp(tmp / "dod_new.bsp")))
    assert "dod_new" in c.post("/profiles/m1/maps/add", data=tok).headers["location"]
    assert "dod_new" in c.get("/profiles/m1").text
    assert c.post("/profiles/m1/maps/remove/dod_new", data=tok).status_code == 303
    monkeypatch.setattr(dialogs, "pick_file", lambda *a, **k: None)
    assert "No%20file" in c.post("/profiles/m1/maps/add", data=tok).headers["location"]

    c.post("/profiles/m1/backups/create", data=tok)
    page = c.get("/profiles/m1").text
    stem = B.list_backups("m1", tmp / "data")[0].path.stem
    assert stem in page
    r = c.post("/profiles/m1/backups/restore", data={**tok, "backup": stem})
    assert "Restored" in r.headers["location"]
    r = c.post("/profiles/m1/backups/restore", data={**tok, "backup": "nope"})
    assert "no%20longer%20exists" in r.headers["location"]

    apps = p.install_dir / "steamapps"
    apps.mkdir()
    (apps / "appmanifest_232290.acf").write_text('"buildid"		"1"')
    monkeypatch.setattr(U, "check_update", lambda d: U.UpdateStatus("1", "2"))
    r = c.post("/profiles/m1/updates/check", data=tok)
    assert "Update%20available" in r.headers["location"]
    assert app.state.supervisor.latest_build == "2"
    assert "update available" in c.get("/profiles/m1").text


def test_update_apply_runs_as_job_and_backs_up(web, monkeypatch):
    import time

    c, app, p, tmp = web
    calls = []
    monkeypatch.setattr(maint_routes, "install_server", lambda d, progress=None: calls.append(d))
    r = c.post("/profiles/m1/updates/apply", data={"csrf": app.state.token})
    assert r.headers["location"] == "/wizard/install/m1"
    for _ in range(50):
        if app.state.jobs.get("m1").state != "running":
            break
        time.sleep(0.1)
    assert app.state.jobs.get("m1").state == "done" and calls == [p.install_dir]
    assert len(B.list_backups("m1", tmp / "data")) == 1


def test_pages_need_token(web):
    c, *_ = web
    for path in ("maps/add", "backups/create", "updates/check", "updates/apply"):
        assert c.post(f"/profiles/m1/{path}", data={"csrf": "x"}).status_code == 403


def test_backups_made_in_the_same_clock_tick_do_not_overwrite(tmp_path, monkeypatch):
    from datetime import datetime as real

    class Frozen(real):
        @classmethod
        def now(cls, tz=None):
            return real(2026, 1, 1, 12, 0, 0, 5)

    monkeypatch.setattr(B, "datetime", Frozen)
    p = server(tmp_path)
    ProfileStore(tmp_path / "p").create(p)
    paths = {B.create_backup(p, tmp_path / "data", keep=9) for _ in range(3)}
    assert len(paths) == 3 and len(B.list_backups("m1", tmp_path / "data")) == 3
