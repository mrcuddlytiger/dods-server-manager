import pytest

from dodsm.services import bots as B
from dodsm.services.profiles import AddonSpec, Profile, ProfileStore

STATUS = """hostname: x
players : 1 humans, 2 bots (16 max)
# userid name                uniqueid            connected ping loss state  adr
#      2 "Andrew"            STEAM_1:0:123       01:00       30    0 active 10.0.0.2:27005
#     10 "kitfisto"          BOT                                     active
#      3 "[RCB]Fillmore"      BOT                                     active
"""


@pytest.fixture
def env(tmp_path):
    store = ProfileStore(tmp_path / "p")
    prof = store.create(
        Profile(name="a", install_dir=tmp_path / "srv", addons=[AddonSpec(name="rcbot2", bots=4)])
    )
    rc = tmp_path / "srv/dod/addons/rcbot2"
    (rc / "config").mkdir(parents=True)
    (rc / "config/config.ini").write_text("rcbotd config max_bots 0\nrcbot_supermode 0\n")
    (rc / "profiles").mkdir()
    (rc / "profiles/1.ini").write_text(
        "# Bot Profile\nname = [RCB]Emotional\naim_skill = 75\nbraveness = 85\n"
        "sensitivity = 12\nteam = 2\nclass = 3\nvisionticks = 65\n"
    )
    (rc / "profiles/2.ini").write_text("name = n00b\naim_skill = 20\nteam = -1\nclass = -1\n")
    return store, prof, tmp_path


def form(**kw):
    base = dict(
        name="Bob", aim_skill="50", braveness="40", sensitivity="9", team="3", **{"class": "2"}
    )
    return {**base, **kw}


def test_parse_status_separates_bots_from_people():
    rows = B.parse_status(STATUS)
    assert [(r.userid, r.name, r.is_bot) for r in rows] == [
        (2, "Andrew", False), (10, "kitfisto", True), (3, "[RCB]Fillmore", True),
    ]  # fmt: skip


def test_count_saved_and_sent_live(env):
    store, prof, tmp = env
    sent = []
    prof = B.set_count(prof, store, 6, True, run=lambda p, c: sent.append(c), live=True)
    assert sent == ["rcbotd config max_bots 6", "rcbot_supermode 1"]
    ini = (tmp / "srv/dod/addons/rcbot2/config/config.ini").read_text()
    assert "rcbotd config max_bots 6" in ini and "rcbot_supermode 1" in ini
    assert store.load("a").addons[0].bots == 6
    with pytest.raises(B.BotError, match="0 to 24"):
        B.set_count(prof, store, 25, False)


def test_settings_validate_persist_and_survive_reload(env):
    store, prof, tmp = env
    sent = []
    values = {s.key: s.default for s in B.SETTINGS}
    values.update(rcbot_melee_only="on", rcbot_speed_boost="1.5", rcbot_force_class="4")
    prof = B.save_settings(prof, store, values, run=lambda p, c: sent.append(c), live=True)
    ini = (tmp / "srv/dod/addons/rcbot2/config/config.ini").read_text()
    assert "rcbot_melee_only 1" in ini and "rcbot_speed_boost 1.5" in ini
    assert "rcbot_force_class 4" in ini and "rcbot_melee_only 1" in sent
    assert B.current_settings(store.load("a"))["rcbot_melee_only"] == "1"
    for bad in ({"rcbot_speed_boost": "9"}, {"rcbot_force_class": "99"}, {"rcbot_addbottime": "x"}):
        with pytest.raises(B.BotError):
            B.save_settings(prof, store, {**values, **bad})
    B.reset_settings(prof, store)
    assert "rcbot_melee_only 0" in (tmp / "srv/dod/addons/rcbot2/config/config.ini").read_text()


def test_bad_saved_settings_are_rejected_by_the_profile():
    with pytest.raises(ValueError):
        AddonSpec(name="rcbot2", settings={"rcbot_x": "1\nexec evil"})
    with pytest.raises(ValueError):
        AddonSpec(name="rcbot2", settings={"sv_cheats": "1"})


def test_kick_refuses_humans_and_missing(env):
    _, prof, _ = env
    sent = []

    def run(p, c):
        sent.append(c)
        return STATUS

    B.kick(prof, 10, run=run)
    assert sent[-1] == "kickid 10"
    with pytest.raises(B.BotError, match="human"):
        B.kick(prof, 2, run=run)
    with pytest.raises(B.BotError, match="no longer"):
        B.kick(prof, 99, run=run)
    assert "kickid 2" not in sent


def test_roster_read_edit_add_delete(env):
    _, prof, tmp = env
    assert [(b.id, b.name, b.team) for b in B.read_roster(prof)] == [
        (1, "[RCB]Emotional", "2"),
        (2, "n00b", "-1"),
    ]
    B.save_roster_bot(prof, 1, form(name="Sarge"))
    text = (tmp / "srv/dod/addons/rcbot2/profiles/1.ini").read_text()
    assert "name = Sarge" in text and "visionticks = 65" in text and "# Bot Profile" in text
    new_id = B.add_roster_bot(prof, form(name="Newbie"))
    assert new_id == 3 and B.read_roster(prof)[-1].name == "Newbie"
    B.delete_roster_bot(prof, 3)
    assert [b.id for b in B.read_roster(prof)] == [1, 2]
    for bad in (form(name=""), form(name='a"b'), form(name="x" * 40), form(aim_skill="101"),
                form(team="9"), form(**{"class": "8"})):  # fmt: skip
        with pytest.raises(B.BotError):
            B.save_roster_bot(prof, 1, bad)
    with pytest.raises(B.BotError, match="no longer exists"):
        B.save_roster_bot(prof, 77, form())


def test_cannot_empty_the_roster(env):
    _, prof, _ = env
    B.delete_roster_bot(prof, 1)
    with pytest.raises(B.BotError, match="at least one"):
        B.delete_roster_bot(prof, 2)
