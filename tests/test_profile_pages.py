from fastapi.testclient import TestClient

from dodsm.app import create_app
from dodsm.services import profiles as P
from dodsm.services.profiles import ProfileStore


def client(tmp_path, monkeypatch=None):
    app = create_app(ProfileStore(tmp_path / "p"))
    return TestClient(app, follow_redirects=False), app


def form(app, tmp_path, **kw):
    base = {
        "csrf": app.state.token, "name": "lan", "hostname": "Night",
        "install_dir": str(tmp_path / "srv"), "game_port": "27015", "bind_ip": "",
        "max_players": "20", "lan_only": "on", "start_map": "dod_flash",
        "mapcycle": "dod_flash\ndod_anzio", "motd": "", "extra_cfg": "", "extra_args": "",
    }  # fmt: skip
    return {**base, **kw}


def test_create_requires_token(tmp_path):
    c, app = client(tmp_path)
    r = c.post("/profiles", data=form(app, tmp_path, csrf="wrong"))
    assert r.status_code == 403
    assert app.state.profiles.list() == []


def test_create_edit_apply_copy_delete(tmp_path):
    c, app = client(tmp_path)
    assert c.post("/profiles", data=form(app, tmp_path)).status_code == 303
    assert "lan" in c.get("/").text

    r = c.post("/profiles/lan", data=form(app, tmp_path, hostname="Day", max_players="12"))
    assert r.status_code == 303
    page = c.get("/profiles/lan").text
    assert 'value="Day"' in page and "+maxplayers 12" in page

    c.post("/profiles/lan/apply", data={"csrf": app.state.token})
    cfg = (tmp_path / "srv/dod/cfg/server.cfg").read_text()
    assert 'hostname "Day"' in cfg

    r = c.post(
        "/profiles/lan/copy",
        data={"csrf": app.state.token, "new_name": "b", "new_dir": str(tmp_path / "b")},
    )
    assert r.status_code == 303 and app.state.profiles.list() == ["b", "lan"]

    assert c.post("/profiles/b/delete", data={"csrf": app.state.token}).status_code == 303
    assert app.state.profiles.list() == ["lan"]


def test_validation_error_reshown(tmp_path):
    c, app = client(tmp_path)
    r = c.post("/profiles", data=form(app, tmp_path, game_port="80"))
    assert r.status_code == 422 and "game_port" in r.text
    r = c.post("/profiles", data=form(app, tmp_path, game_port="abc"))
    assert r.status_code == 422 and "must be a number" in r.text
    assert app.state.profiles.list() == []


def test_rcon_password_goes_to_keychain_not_file(tmp_path, monkeypatch):
    saved = {}
    monkeypatch.setattr(P.keyring, "set_password", lambda s, u, p: saved.update({u: p}))
    monkeypatch.setattr(P.keyring, "get_password", lambda s, u: saved.get(u))
    c, app = client(tmp_path)
    c.post("/profiles", data=form(app, tmp_path))
    c.post("/profiles/lan", data=form(app, tmp_path, rcon_password="s3cret"))
    assert saved == {"lan": "s3cret"}
    assert "s3cret" not in (tmp_path / "p/lan.json").read_text()
    assert "keyring:dodsm/lan" in (tmp_path / "p/lan.json").read_text()


def test_unknown_profile_404(tmp_path):
    c, _ = client(tmp_path)
    assert c.get("/profiles/nope").status_code == 404


def test_start_stop_from_page_with_fake_server(tmp_path):
    from dodsm.services.process import ProcessManager, python_fake_command

    mgr = ProcessManager(tmp_path / "data", command_for=python_fake_command)
    app = create_app(ProfileStore(tmp_path / "p"), mgr)
    c = TestClient(app, follow_redirects=False)
    c.post("/profiles", data=form(app, tmp_path, game_port="27555"))
    try:
        assert c.post("/profiles/lan/start", data={"csrf": app.state.token}).status_code == 303
        page = c.get("/profiles/lan").text
        assert 'badge" title="process' in page and ">running<" in page and ">Stop<" in page
        assert c.post("/profiles/lan/start", data={"csrf": "bad"}).status_code == 403
        r = c.post("/profiles/lan/start", data={"csrf": app.state.token})
        assert (
            "already+running" in r.headers["location"]
            or "already%20running" in r.headers["location"]
        )
    finally:
        c.post("/profiles/lan/stop", data={"csrf": app.state.token})
    assert "stopped" in c.get("/profiles/lan").text
