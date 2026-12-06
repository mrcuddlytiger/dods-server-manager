import pytest

from dodsm.services import install as inst
from dodsm.services.steamcmd import InstallError


def test_explain_failure_disk():
    assert "disk space" in inst.explain_failure(["ERROR! Not enough disk space"])


def test_explain_failure_default():
    assert "retry" in inst.explain_failure([])


def test_find_srcds(tmp_path):
    assert inst.find_srcds(tmp_path) is None
    (tmp_path / "srcds.exe").write_bytes(b"")
    assert inst.find_srcds(tmp_path) == tmp_path / "srcds.exe"


def test_install_success_with_fake_steamcmd(tmp_path, monkeypatch):
    monkeypatch.setattr(inst, "ensure_steamcmd", lambda d, p: tmp_path / "steamcmd.exe")

    def fake_run(exe, args):
        (tmp_path / "srv" / "srcds.exe").write_bytes(b"")
        yield inst.SUCCESS_MARKER

    monkeypatch.setattr(inst, "run_steamcmd", fake_run)
    out = []
    srcds = inst.install_server(tmp_path / "srv", progress=out.append)
    assert srcds.name == "srcds.exe"


def test_install_failure_message(tmp_path, monkeypatch):
    monkeypatch.setattr(inst, "ensure_steamcmd", lambda d, p: tmp_path / "steamcmd.exe")
    monkeypatch.setattr(inst, "run_steamcmd", lambda e, a: iter(["ERROR! Timeout"]))
    with pytest.raises(InstallError, match="Steam could not be reached"):
        inst.install_server(tmp_path / "srv")


def test_find_srcds_prefers_64bit(tmp_path):
    (tmp_path / "srcds.exe").write_bytes(b"")
    (tmp_path / "srcds_win64.exe").write_bytes(b"")
    assert inst.find_srcds(tmp_path).name == "srcds_win64.exe"
