import pytest

from dodsm.services import srcds64 as s
from dodsm.services.steamcmd import InstallError


@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    monkeypatch.setattr(s, "cache_path", lambda: tmp_path / "cache" / s.EXE_NAME)
    monkeypatch.setattr(s, "candidate_tf2_dirs", lambda extra=None: list(extra or []))
    monkeypatch.setattr(s, "ensure_steamcmd", lambda d, p: tmp_path / "steamcmd.exe")


def test_already_present(tmp_path):
    (tmp_path / s.EXE_NAME).write_bytes(b"x")
    assert s.ensure_srcds_win64(tmp_path) == tmp_path / s.EXE_NAME


def test_uses_existing_tf2_install(tmp_path):
    tf2 = tmp_path / "tf2"
    tf2.mkdir()
    (tf2 / s.EXE_NAME).write_bytes(b"x")
    srv = tmp_path / "srv"
    srv.mkdir()
    out = s.ensure_srcds_win64(srv, extra_dirs=[tf2])
    assert out.read_bytes() == b"x"


def test_declined_download_raises(tmp_path):
    srv = tmp_path / "srv"
    srv.mkdir()
    with pytest.raises(InstallError, match="not downloaded"):
        s.ensure_srcds_win64(srv, confirm_download=lambda m: False)


def test_download_copies_caches_and_cleans_up(tmp_path, monkeypatch):
    monkeypatch.setattr(s, "free_space_gb", lambda p: 100.0)
    seen = {}

    def fake_run(exe, args):
        tmp = args[args.index("+force_install_dir") + 1]
        seen["tmp"] = tmp
        from pathlib import Path

        (Path(tmp) / s.EXE_NAME).write_bytes(b"launcher")
        (Path(tmp) / "junk.bin").write_bytes(b"junk")
        yield s.TF2_SUCCESS_MARKER

    monkeypatch.setattr(s, "run_steamcmd", fake_run)
    srv = tmp_path / "srv"
    srv.mkdir()
    warnings = []
    out = s.ensure_srcds_win64(
        srv, confirm_download=lambda m: warnings.append(m) or True, temp_parent=tmp_path / "t"
    )
    assert out.read_bytes() == b"launcher"
    assert s.cache_path().read_bytes() == b"launcher"
    assert "10.5 GB" in warnings[0]
    from pathlib import Path

    assert not Path(seen["tmp"]).exists()


def test_not_enough_space(tmp_path, monkeypatch):
    monkeypatch.setattr(s, "free_space_gb", lambda p: 2.0)
    srv = tmp_path / "srv"
    srv.mkdir()
    with pytest.raises(InstallError, match="2.0 GB free"):
        s.ensure_srcds_win64(srv, confirm_download=lambda m: True, temp_parent=tmp_path / "t")
