import json
from pathlib import Path

import pytest

from dodsm.services import profiles as P
from dodsm.services.config import launch_args, launch_command, render_server_cfg, write_config
from dodsm.services.profiles import AddonSpec, Profile, ProfileError, ProfileStore


def make(tmp_path: Path, **kw) -> Profile:
    kw.setdefault("name", "lan")
    kw.setdefault("install_dir", tmp_path / "srv")
    return Profile(**kw)


def test_roundtrip_and_list(tmp_path):
    store = ProfileStore(tmp_path / "p")
    store.create(make(tmp_path))
    assert store.list() == ["lan"]
    assert store.load("lan").game_port == 27015
    with pytest.raises(ProfileError):
        store.create(make(tmp_path))


def test_update_reflected_in_files_and_launch(tmp_path):
    store = ProfileStore(tmp_path / "p")
    store.create(make(tmp_path))
    prof = store.update("lan", hostname="Night", max_players=16, game_port=27016, lan_only=False)
    write_config(prof)
    cfg = (prof.install_dir / "dod/cfg/server.cfg").read_text()
    assert 'hostname "Night"' in cfg and "sv_lan 0" in cfg
    args = launch_args(prof)
    assert args[args.index("-port") + 1] == "27016"
    assert args[args.index("+maxplayers") + 1] == "16"
    assert args[args.index("+sv_lan") + 1] == "0"


def test_mapcycle_motd_extra(tmp_path):
    prof = make(
        tmp_path, mapcycle=["dod_flash", "dod_anzio"], motd="Hi", extra_cfg="mp_timelimit 20"
    )
    write_config(prof)
    assert (prof.install_dir / "dod/cfg/mapcycle.txt").read_text() == "dod_flash\ndod_anzio\n"
    assert (prof.install_dir / "dod/cfg/motd.txt").read_text() == "Hi\n"
    assert "mp_timelimit 20" in (prof.install_dir / "dod/cfg/server.cfg").read_text()


def test_metamod_gets_two_maps_and_rcbot_lines(tmp_path):
    prof = make(
        tmp_path, start_map="dod_flash", mapcycle=["dod_flash", "dod_avalanche"],
        addons=[AddonSpec(name="metamod"), AddonSpec(name="rcbot2", bots=8, supermode=True)],
    )  # fmt: skip
    args = launch_args(prof)
    assert [args[i + 1] for i, a in enumerate(args) if a == "+map"] == [
        "dod_flash",
        "dod_avalanche",
    ]
    ini = prof.install_dir / "dod/addons/rcbot2/config/config.ini"
    ini.parent.mkdir(parents=True)
    ini.write_text(
        "# c\nrcbotd config min_bots 3\nrcbotd config max_bots 10\nrcbot_supermode 0\nother 1\n"
    )
    write_config(prof)
    out = ini.read_text()
    assert "rcbotd config min_bots -1" in out and "rcbotd config max_bots 8" in out
    assert "rcbot_supermode 1" in out and "other 1" in out and out.count("max_bots") == 1


def test_rcon_password_only_in_cfg_when_given(tmp_path):
    prof = make(tmp_path)
    assert "rcon_password" not in render_server_cfg(prof)
    assert 'rcon_password "s3"' in render_server_cfg(prof, "s3")
    assert "s3" not in prof.model_dump_json()


def test_validation(tmp_path):
    for bad in (
        {"name": "bad name"}, {"game_port": 80}, {"start_map": "a b"},
        {"hostname": 'x"; quit'}, {"rcon_secret": "plaintext"},
    ):  # fmt: skip
        with pytest.raises(ValueError):
            make(tmp_path, **bad)


def test_future_version_rejected(tmp_path):
    store = ProfileStore(tmp_path / "p")
    store.create(make(tmp_path))
    path = tmp_path / "p" / "lan.json"
    data = json.loads(path.read_text())
    data["version"] = 99
    path.write_text(json.dumps(data))
    with pytest.raises(ProfileError, match="newer"):
        store.load("lan")


def test_copy_and_delete(tmp_path, monkeypatch):
    deleted = []
    monkeypatch.setattr(P.keyring, "delete_password", lambda s, u: deleted.append(u))
    store = ProfileStore(tmp_path / "p")
    store.create(make(tmp_path, rcon_secret="keyring:dodsm/lan"))
    with pytest.raises(ProfileError):
        store.copy("lan", "b", tmp_path / "srv")
    new = store.copy("lan", "b", tmp_path / "other")
    assert new.rcon_secret is None and new.hostname == "DoD:S Server"
    store.delete("lan")
    assert deleted == ["lan"] and store.list() == ["b"]


def test_launch_command_needs_install(tmp_path):
    prof = make(tmp_path)
    with pytest.raises(FileNotFoundError):
        launch_command(prof)
    (prof.install_dir).mkdir()
    (prof.install_dir / "srcds_win64.exe").write_bytes(b"")
    assert launch_command(prof)[0].endswith("srcds_win64.exe")


def test_v1_profile_is_migrated(tmp_path):
    store = ProfileStore(tmp_path / "p")
    (tmp_path / "p").mkdir()
    old = {
        "version": 1, "name": "old", "install_dir": str(tmp_path / "x"),
        "addons": [{"name": "rcbot2", "bots": 6, "difficulty": 4}, {"name": "metamod"}],
    }  # fmt: skip
    (tmp_path / "p" / "old.json").write_text(json.dumps(old))
    p = store.load("old")
    assert p.version == 3 and p.addons[0].supermode is True and p.addons[0].bots == 6
    store.save(p)
    assert json.loads((tmp_path / "p" / "old.json").read_text())["version"] == 3
