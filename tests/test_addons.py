import zipfile

import httpx
import pytest

from dodsm.services import addons as A
from dodsm.services.profiles import Profile, ProfileStore


def make_zip(path, files):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return path


@pytest.fixture
def env(tmp_path, monkeypatch):
    zips = {
        "metamod": make_zip(
            tmp_path / "mm.zip", {"addons/metamod/a.dll": "x", "addons/metamod.vdf": "v"}
        ),
        "rcbot2": make_zip(
            tmp_path / "rc.zip", {"addons/rcbot2/config/config.ini": "rcbot_supermode 0\n"}
        ),
        "sourcemod": make_zip(
            tmp_path / "sm.zip",
            {
                "addons/sourcemod/plugins/basic.smx": "b",
                "addons/sourcemod/plugins/disabled/rockthevote.smx": "1",
                "addons/sourcemod/plugins/disabled/nominations.smx": "2",
                "addons/sourcemod/plugins/disabled/mapchooser.smx": "3",
            },
        ),
    }  # fmt: skip
    cat = {
        "metamod": A.Addon("metamod", "Metamod", "1", "u", "h1"),
        "rcbot2": A.Addon("rcbot2", "RCBot2", "2", "u", "h2", requires=["metamod"]),
        "sourcemod": A.Addon(
            "sourcemod", "SourceMod", "3", "u", "h3", requires=["metamod"], opt_in=True,
            disclaimer="may be flagged",
        ),
    }  # fmt: skip
    monkeypatch.setattr(A, "load_catalog", lambda: cat)
    monkeypatch.setattr(A, "fetch", lambda addon, progress, cache=None: zips[addon.name])
    store = ProfileStore(tmp_path / "p")
    prof = store.create(Profile(name="a", install_dir=tmp_path / "srv"))
    (tmp_path / "srv" / "dod").mkdir(parents=True)
    return store, prof, tmp_path


def test_install_pulls_dependency_and_updates_profile(env):
    store, prof, tmp = env
    prof = A.install_addon(prof, store, "rcbot2")
    assert A.installed_addons(prof) == {"metamod": "1", "rcbot2": "2"}
    assert [a.name for a in store.load("a").addons] == ["metamod", "rcbot2"]
    assert (tmp / "srv/dod/addons/metamod.vdf").exists()


def test_remove_respects_dependencies_and_cleans_up(env):
    store, prof, tmp = env
    prof = A.install_addon(prof, store, "rcbot2")
    with pytest.raises(A.AddonError, match="Remove rcbot2 first"):
        A.remove_addon(prof, store, "metamod")
    prof = A.remove_addon(prof, store, "rcbot2")
    prof = A.remove_addon(prof, store, "metamod")
    assert not (tmp / "srv/dod/addons").exists()  # empty folders removed too
    assert store.load("a").addons == []


def test_bot_settings_survive_reinstall(env):
    store, prof, _ = env
    prof = A.install_addon(prof, store, "rcbot2")
    store.update(
        "a",
        addons=[
            {**a.model_dump(), "bots": 7} if a.name == "rcbot2" else a.model_dump()
            for a in prof.addons
        ],
    )
    prof = A.install_addon(store.load("a"), store, "rcbot2")
    assert next(a for a in prof.addons if a.name == "rcbot2").bots == 7


def test_opt_in_needs_disclaimer(env):
    store, prof, _ = env
    with pytest.raises(A.AddonError, match="may be flagged"):
        A.install_addon(prof, store, "sourcemod")
    A.install_addon(prof, store, "sourcemod", accept_disclaimer=True)


def test_needs_installed_server(env):
    store, prof, tmp = env
    (tmp / "srv" / "dod").rmdir()
    with pytest.raises(A.AddonError, match="Install the server first"):
        A.install_addon(prof, store, "metamod")


def test_map_voting_switch(env):
    store, prof, tmp = env
    prof = A.install_addon(prof, store, "sourcemod", accept_disclaimer=True)
    assert not A.map_voting_enabled(prof)
    A.set_map_voting(prof, True)
    assert A.map_voting_enabled(prof)
    A.set_map_voting(prof, False)
    assert not A.map_voting_enabled(prof)
    assert (tmp / "srv/dod/addons/sourcemod/plugins/disabled/mapchooser.smx").exists()


def test_zip_slip_blocked(tmp_path):
    bad = make_zip(tmp_path / "bad.zip", {"../evil.txt": "x"})
    with pytest.raises(A.AddonError, match="Unsafe path"):
        A.safe_extract(bad, tmp_path / "out")
    assert not (tmp_path / "evil.txt").exists()


def test_fetch_checksum_mismatch_is_thrown_away(tmp_path, monkeypatch):
    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def raise_for_status(self):
            pass

        def iter_bytes(self, n):
            yield b"not the real file"

    monkeypatch.setattr(A.httpx, "stream", lambda *a, **k: Resp())
    addon = A.Addon("x", "X", "1", "http://x", "0" * 64)
    with pytest.raises(A.AddonError, match="checksum"):
        A.fetch(addon, lambda _: None, tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_fetch_network_error_is_friendly(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(A.httpx, "stream", boom)
    with pytest.raises(A.AddonError, match="Could not download"):
        A.fetch(A.Addon("x", "X", "1", "http://x", "0" * 64), lambda _: None, tmp_path)


def test_waypoints(env, tmp_path):
    store, prof, _ = env
    f = tmp_path / "dod_flash.rcw"
    f.write_bytes(b"w")
    assert A.add_waypoint_file(prof, f).read_bytes() == b"w"
    with pytest.raises(A.AddonError):
        A.add_waypoint_file(prof, tmp_path / "x.txt")


def test_verify_changes_map_when_metamod_not_active(env):
    store, prof, _ = env
    prof = A.install_addon(prof, store, "rcbot2")
    calls = []

    def run(profile, cmd):
        calls.append(cmd)
        if cmd == "meta list":
            return (
                'Unknown command "meta"'
                if "changelevel" not in " ".join(calls)
                else "1: RCBot2 (2.0)"
            )
        return ""

    checks = A.verify_addons(prof, run=run, sleep=lambda s: None)
    assert [c.ok for c in checks] == [True, True]
    assert any(c.startswith("changelevel") for c in calls)


def test_verify_reports_missing_plugin(env):
    store, prof, _ = env
    prof = A.install_addon(prof, store, "rcbot2")
    checks = A.verify_addons(prof, run=lambda p, c: "Listing 0 plugins")
    assert [(c.name, c.ok) for c in checks] == [("metamod", True), ("rcbot2", False)]


def test_bot_settings_chosen_before_first_install_are_kept(env):
    """The wizard saves bots=N, then setup installs rcbot2 (and Metamod first)."""
    store, prof, _ = env
    prof = store.update("a", addons=[{"name": "rcbot2", "bots": 6, "supermode": True}])
    prof = A.install_addon(prof, store, "rcbot2")
    spec = next(a for a in store.load("a").addons if a.name == "rcbot2")
    assert (spec.bots, spec.supermode) == (6, True)
    assert [a.name for a in prof.addons] == ["metamod", "rcbot2"]
