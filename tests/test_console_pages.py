from fastapi.testclient import TestClient

from dodsm.app import create_app
from dodsm.services.profiles import Profile, ProfileStore
from tests.test_rcon import StubServer


def setup(tmp_path, port=27015):
    app = create_app(ProfileStore(tmp_path / "p"))
    app.state.profiles.create(
        Profile(name="a", install_dir=tmp_path / "a", game_port=port, bind_ip="127.0.0.1")
    )
    return TestClient(app), app


def test_status_stopped_and_console_page(tmp_path):
    c, _ = setup(tmp_path)
    assert "Stopped" in c.get("/profiles/a/status").text
    page = c.get("/profiles/a/console")
    assert page.status_code == 200 and "/profiles/a/console/stream" in page.text
    assert c.get("/profiles/nope/status").status_code == 404


def test_rcon_route_needs_token_and_explains_missing_password(tmp_path):
    c, app = setup(tmp_path)
    assert c.post("/profiles/a/rcon", data={"command": "status", "csrf": "x"}).status_code == 403
    r = c.post("/profiles/a/rcon", data={"command": "status", "csrf": app.state.token})
    assert "no RCON password" in r.text


def test_rcon_route_runs_command_against_stub(tmp_path):
    stub = StubServer(password="pw", replies={"status": "hostname: <test>"})
    c, app = setup(tmp_path, port=stub.port)
    store = app.state.profiles
    from dodsm.services.profiles import set_rcon_password

    p = store.load("a")
    store.update("a", rcon_secret=set_rcon_password(p, "pw"))
    r = c.post("/profiles/a/rcon", data={"command": "status", "csrf": app.state.token})
    assert "hostname: &lt;test&gt;" in r.text  # escaped
    assert stub.commands == ["status"]


def test_ensure_rcon_creates_once(tmp_path, memory_keyring):
    store = ProfileStore(tmp_path / "p")
    p = store.create(Profile(name="a", install_dir=tmp_path / "a"))
    p = store.ensure_rcon(p)
    first = memory_keyring.data[("dodsm", "a")]
    assert p.rcon_secret == "keyring:dodsm/a" and len(first) >= 20
    store.ensure_rcon(p)
    assert memory_keyring.data[("dodsm", "a")] == first


def test_console_page_has_log_filters(tmp_path):
    c, _ = setup(tmp_path)
    page = c.get("/profiles/a/console").text
    for control in ('id="filter"', 'id="problems"', 'id="pause"', 'id="clear"'):
        assert control in page


def test_console_prefill_and_server_header(tmp_path):
    c, _ = setup(tmp_path)
    page = c.get("/profiles/a/console", params={"cmd": 'say "hi" <b>'}).text
    assert 'value="say &#34;hi&#34; &lt;b&gt;"' in page  # escaped, not injected
    assert "stopped" in page and "/profiles/a/bots" in page and "Quick:" in page


def test_command_cheat_sheet(tmp_path):
    c, _ = setup(tmp_path)
    page = c.get("/commands").text
    for text in ("mp_timelimit", "kickid", "rcbotd config max_bots", "meta list", "Use in console"):
        assert text in page
    assert (
        "Use in console"
        not in TestClient(create_app(ProfileStore(tmp_path / "e"))).get("/commands").text
    )
