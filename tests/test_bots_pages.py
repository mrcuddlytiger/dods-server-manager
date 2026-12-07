from fastapi.testclient import TestClient

from dodsm.app import create_app
from dodsm.services import bots as B
from dodsm.services.profiles import AddonSpec, Profile, ProfileStore


def setup(tmp_path, with_bots=True):
    app = create_app(ProfileStore(tmp_path / "p"))
    addons = [AddonSpec(name="rcbot2", bots=4)] if with_bots else []
    app.state.profiles.create(Profile(name="a", install_dir=tmp_path / "srv", addons=addons))
    rc = tmp_path / "srv/dod/addons/rcbot2"
    (rc / "config").mkdir(parents=True)
    (rc / "config/config.ini").write_text("rcbotd config max_bots 0\n")
    (rc / "profiles").mkdir()
    (rc / "profiles/1.ini").write_text("name = Alpha\naim_skill = 60\nteam = 2\nclass = 3\n")
    return TestClient(app, follow_redirects=False), app


def post(c, app, path, **data):
    return c.post(path, data={"csrf": app.state.token, **data})


def test_bots_page_shows_every_control(tmp_path):
    c, _ = setup(tmp_path)
    page = c.get("/profiles/a/bots").text
    assert "How many bots" in page and "Alpha" in page and "rcbot_melee_only" in page
    assert "/profiles/a/bots/live" in page and 'name="bots"' in page and ">Bots<" in page


def test_page_without_the_add_on_offers_install(tmp_path):
    c, _ = setup(tmp_path, with_bots=False)
    assert "not installed" in c.get("/profiles/a/bots").text


def test_actions_need_the_session_token(tmp_path):
    c, app = setup(tmp_path)
    for path in ("count", "settings", "settings/reset", "roster/add", "roster/1", "remove-all"):
        assert c.post(f"/profiles/a/bots/{path}", data={"csrf": "bad"}).status_code == 403


def test_count_and_settings_save_while_stopped(tmp_path):
    c, app = setup(tmp_path)
    r = post(c, app, "/profiles/a/bots/count", bots="7", hard="on")
    assert r.status_code == 303 and "notice=" in r.headers["location"]
    spec = app.state.profiles.load("a").addons[0]
    assert (spec.bots, spec.supermode) == (7, True)
    r = post(c, app, "/profiles/a/bots/count", bots="99")
    assert "error=" in r.headers["location"]
    r = post(c, app, "/profiles/a/bots/settings", rcbot_melee_only="1", rcbot_force_class="2",
             rcbot_speed_boost="1.2", rcbot_addbottime="5")  # fmt: skip
    assert "notice=" in r.headers["location"]
    cur = B.current_settings(app.state.profiles.load("a"))
    assert cur["rcbot_melee_only"] == "1" and cur["rcbot_taunt"] == "0"  # unticked = off
    assert cur["rcbot_force_class"] == "2" and cur["rcbot_speed_boost"] == "1.2"


def test_roster_actions(tmp_path):
    c, app = setup(tmp_path)
    fields = dict(name="Beta", team="3", aim_skill="70", braveness="50", sensitivity="9")
    fields["class"] = "1"
    assert "notice=" in post(c, app, "/profiles/a/bots/roster/add", **fields).headers["location"]
    names = [b.name for b in B.read_roster(app.state.profiles.load("a"))]
    assert names == ["Alpha", "Beta"]
    fields["name"] = "Gamma"
    post(c, app, "/profiles/a/bots/roster/2", **fields)
    assert "Gamma" in c.get("/profiles/a/bots").text
    post(c, app, "/profiles/a/bots/roster/2/delete")
    assert [b.name for b in B.read_roster(app.state.profiles.load("a"))] == ["Alpha"]
    bad = post(c, app, "/profiles/a/bots/roster/1", **{**fields, "name": 'x"y'})
    assert "error=" in bad.headers["location"]


def test_live_list_when_stopped_and_kick_is_safe(tmp_path):
    c, app = setup(tmp_path)
    assert "stopped" in c.get("/profiles/a/bots/live").text
    r = post(c, app, "/profiles/a/bots/kick", userid="abc")
    assert "Pick a bot" in r.text
    assert c.get("/profiles/nope/bots").status_code == 404


def test_bots_on_disk_but_missing_from_the_profile_are_adopted(tmp_path):
    """Two profiles can share a folder; the one without the add-on entry must still see the bots."""
    c, app = setup(tmp_path, with_bots=False)
    (tmp_path / "srv/dod/addons/rcbot2/config/config.ini").write_text(
        "rcbotd config max_bots 5\nrcbot_supermode 1\n"
    )
    (tmp_path / "srv/dod/addons/metamod").mkdir(parents=True)
    from dodsm.services import addons as A

    A._write_manifest(
        app.state.profiles.load("a"),
        {"metamod": {"version": "1", "files": []}, "rcbot2": {"version": "2", "files": []}},
    )
    page = c.get("/profiles/a/bots").text
    assert "not installed" not in page and "How many bots" in page
    spec = next(a for a in app.state.profiles.load("a").addons if a.name == "rcbot2")
    assert (spec.bots, spec.supermode) == (5, True)
