import time

import pytest
from fastapi.testclient import TestClient

from dodsm.app import create_app
from dodsm.services import setup
from dodsm.services.process import ProcessManager, python_fake_command
from dodsm.services.profiles import ProfileStore


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(setup, "steam_reachable", lambda timeout=4.0: True)
    monkeypatch.setattr(setup, "find_existing", lambda extra=None: None)
    calls = []

    def fake_setup(profile, store, progress, big, steamcmd_dir=None):
        calls.append((profile.name, big))
        progress("fake install")
        if profile.name == "boom":
            raise RuntimeError("Steam could not be reached")

    monkeypatch.setattr(setup, "run_setup", fake_setup)
    mgr = ProcessManager(tmp_path / "data", command_for=python_fake_command)
    app = create_app(ProfileStore(tmp_path / "p"), mgr)
    return TestClient(app, follow_redirects=False), app, calls, tmp_path


def post(c, app, step, action="next", **kw):
    return c.post("/wizard", data={"csrf": app.state.token, "step": step, "action": action, **kw})


def base(tmp_path, **kw):
    v = {
        "name": "w1", "install_dir": str(tmp_path / "w1"), "hostname": "Hi", "max_players": "16",
        "start_map": "dod_flash", "lan_only": "on", "consent": "on",
        "bots_on": "on", "bots": "6", "hard": "",
    }  # fmt: skip
    return {**v, **kw}


def wait_job(app, name):
    for _ in range(50):
        if app.state.jobs.get(name).state != "running":
            return app.state.jobs.get(name)
        time.sleep(0.1)
    raise AssertionError("job did not finish")


def test_empty_dashboard_offers_wizard(env):
    c, *_ = env
    assert "Set up your first server" in c.get("/cards").text
    assert "/wizard" in c.get("/").text


def test_wizard_steps_and_validation(env):
    c, app, _, tmp = env
    page = c.get("/wizard")
    assert page.status_code == 200 and "Welcome" in page.text
    # consent needed when the launcher is not cached
    r = post(c, app, 1, **base(tmp, consent=""))
    assert r.status_code == 422 and "accept the download" in r.text
    assert "Name and folder" in post(c, app, 1, **base(tmp)).text
    r = post(c, app, 2, **base(tmp, name="bad name"))
    assert r.status_code == 422 and "letters, digits" in r.text
    r = post(c, app, 3, **base(tmp, max_players="x"))
    assert r.status_code == 422
    assert "Network" in post(c, app, 3, **base(tmp)).text
    assert "Number of bots" in post(c, app, 4, **base(tmp)).text
    assert "Review" in post(c, app, 5, **base(tmp)).text
    r = post(c, app, 5, **base(tmp, bots="99"))
    assert r.status_code == 422 and "Bots:" in r.text
    assert "Network" in post(c, app, 5, action="back", **base(tmp)).text


def test_unchecked_lan_only_is_kept(env):
    c, app, _, tmp = env
    data = base(tmp)
    del data["lan_only"]
    r = post(c, app, 4, **data)
    assert "Number of bots" in r.text
    r = post(c, app, 5, **{**data, "lan_only": ""})  # the browser carries it as a hidden field
    assert "Review" in r.text and "<td>LAN only</td><td>no</td>" in r.text


def test_install_creates_profile_runs_job_and_shows_join_address(env):
    c, app, calls, tmp = env
    r = c.post("/wizard/install", data={"csrf": app.state.token, **base(tmp)})
    assert r.status_code == 303 and r.headers["location"] == "/wizard/install/w1"
    wait_job(app, "w1")
    assert calls == [("w1", True)]
    saved = app.state.profiles.load("w1")
    assert saved.max_players == 16
    assert [(a.name, a.bots) for a in saved.addons] == [("rcbot2", 6)]
    frag = c.get("/wizard/job/w1").text
    assert "Your server is ready" in frag and "steam://connect/" in frag and ":27015" in frag


def test_failed_job_shows_error_and_retry(env):
    c, app, calls, tmp = env
    c.post("/wizard/install", data={"csrf": app.state.token, **base(tmp, name="boom")})
    assert wait_job(app, "boom").state == "failed"
    frag = c.get("/wizard/job/boom").text
    assert "Steam could not be reached" in frag and "Try again" in frag
    c.post("/wizard/retry/boom", data={"csrf": app.state.token})
    wait_job(app, "boom")
    assert len(calls) == 2


def test_wizard_needs_token(env):
    c, _, _, tmp = env
    assert c.post("/wizard", data={"csrf": "no", "step": 1, **base(tmp)}).status_code == 403


def test_cards_show_status_light(env):
    c, app, _, tmp = env
    c.post("/wizard/install", data={"csrf": app.state.token, **base(tmp)})
    wait_job(app, "w1")
    html = c.get("/cards").text
    assert "w1" in html and "light grey" in html and "Stopped" in html


def test_no_bots_means_no_addons(env):
    c, app, _, tmp = env
    r = post(c, app, 5, **base(tmp, bots_on=""))
    assert "Review" in r.text and "<td>Bots</td><td>none</td>" in r.text
    c.post("/wizard/install", data={"csrf": app.state.token, **base(tmp, bots_on="")})
    wait_job(app, "w1")
    assert app.state.profiles.load("w1").addons == []
