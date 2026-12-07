import re

from fastapi.testclient import TestClient

from dodsm.app import create_app
from dodsm.services import dialogs
from dodsm.services.process import ProcessManager, python_fake_command
from dodsm.services.profiles import Profile, ProfileStore


def make(tmp_path):
    mgr = ProcessManager(tmp_path / "data", command_for=python_fake_command)
    app = create_app(ProfileStore(tmp_path / "p"), mgr)
    app.state.profiles.create(Profile(name="a", install_dir=tmp_path / "a", game_port=27631))
    return TestClient(app), app


def test_card_start_and_stop_buttons(tmp_path):
    c, app = make(tmp_path)
    tok = {"csrf": app.state.token}
    html = c.get("/cards").text
    assert "/cards/a/start" in html and "/cards/a/stop" not in html
    assert "/profiles/a" in html and "/profiles/a/console" in html  # Edit and Console
    try:
        html = c.post("/cards/a/start", data=tok).text
        assert "/cards/a/stop" in html and "/cards/a/restart" in html
    finally:
        html = c.post("/cards/a/stop", data=tok).text
    assert "/cards/a/start" in html and "/cards/a/stop" not in html


def test_card_action_errors_show_on_the_card(tmp_path):
    c, app = make(tmp_path)
    tok = {"csrf": app.state.token}
    try:
        c.post("/cards/a/start", data=tok)
        assert "already running" in c.post("/cards/a/start", data=tok).text
    finally:
        c.post("/cards/a/stop", data=tok)
    assert c.post("/cards/a/start", data={"csrf": "bad"}).status_code == 403
    assert c.post("/cards/a/explode", data=tok).status_code == 404


def test_pick_folder_fills_the_field(tmp_path, monkeypatch):
    c, app = make(tmp_path)
    seen = {}

    def fake(initial, title):
        seen["initial"] = initial
        return "D:\Games\dods"

    monkeypatch.setattr(dialogs, "pick_folder", fake)
    r = c.post(
        "/pick-folder",
        data={"csrf": app.state.token, "field": "install_dir", "label": "Install folder",
              "install_dir": "C:/old"},
    )  # fmt: skip
    assert seen["initial"] == "C:/old"
    assert 'value="D:/Games/dods"' in r.text and 'id="pick-install_dir"' in r.text


def test_pick_folder_cancel_keeps_value_and_checks_input(tmp_path, monkeypatch):
    c, app = make(tmp_path)
    monkeypatch.setattr(dialogs, "pick_folder", lambda i, t: None)
    tok = app.state.token
    r = c.post("/pick-folder", data={"csrf": tok, "field": "new_dir", "new_dir": "E:/x"})
    assert 'value="E:/x"' in r.text
    assert c.post("/pick-folder", data={"csrf": tok, "field": 'x"><script>'}).status_code == 400
    assert c.post("/pick-folder", data={"csrf": "no", "field": "new_dir"}).status_code == 403


def test_forms_have_browse_buttons(tmp_path, monkeypatch):
    c, _ = make(tmp_path)
    assert len(re.findall(r"/pick-folder", c.get("/profiles/a").text)) == 2  # folder + copy
    token = c.get("/wizard").text
    tok = re.search(r'name="csrf" value="([^"]+)"', token).group(1)
    form = {"csrf": tok, "step": "1", "action": "next", "name": "w", "install_dir": "C:/w",
            "hostname": "h", "max_players": "8", "start_map": "dod_flash", "lan_only": "on",
            "consent": "on"}  # fmt: skip
    from dodsm.services import setup

    monkeypatch.setattr(setup, "steam_reachable", lambda timeout=4.0: True)
    step2 = c.post("/wizard", data=form).text
    assert 'id="pick-install_dir"' in step2 and "Browse..." in step2


def test_update_notice_only_when_the_build_really_differs(tmp_path):
    """Regression: `c.update` in the template was dict.update, so the notice always showed."""
    c, app = make(tmp_path)
    manifest = tmp_path / "a" / "steamapps" / "appmanifest_232290.acf"
    manifest.parent.mkdir(parents=True)
    manifest.write_text('"AppState"\n{\n\t"buildid"\t\t"100"\n}\n')
    assert "update is available" not in c.get("/cards").text  # nothing known yet
    app.state.supervisor.latest_build = "100"
    assert "update is available" not in c.get("/cards").text  # same build
    app.state.supervisor.latest_build = "101"
    assert "update is available" in c.get("/cards").text  # newer build exists
