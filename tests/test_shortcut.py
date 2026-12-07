from pathlib import Path
from types import SimpleNamespace

import pytest

from dodsm.services import shortcut as S


def test_paths_travel_in_environment_not_in_the_script(tmp_path):
    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"], seen["env"] = cmd, kw["env"]
        return SimpleNamespace(returncode=0, stdout=f"{tmp_path / 'x.lnk'}\n", stderr="")

    evil = tmp_path / "a'; calc; '"
    out = S.create_shortcut("Programs", folder=evil, run=fake_run)
    assert isinstance(out, Path)
    assert seen["cmd"][:4] == ["powershell", "-NoProfile", "-NonInteractive", "-Command"]
    assert str(evil) not in seen["cmd"][-1]  # never pasted into the command text
    assert seen["env"]["DODSM_DIR"] == str(evil)
    assert seen["env"]["DODSM_ARGS"] == "-m dodsm app" and seen["env"]["DODSM_KIND"] == "Programs"


def test_errors_are_friendly():
    bad = lambda cmd, **kw: SimpleNamespace(returncode=1, stdout="", stderr="boom")  # noqa: E731
    with pytest.raises(S.ShortcutError, match="boom"):
        S.create_shortcut(run=bad)
    with pytest.raises(S.ShortcutError):
        S.create_shortcut("Nowhere")


def test_launcher_prefers_windowless_python():
    assert S.windowless_python().name in ("pythonw.exe", "python.exe", "python", "python3")


def test_packaged_app_is_its_own_launcher(monkeypatch, tmp_path):
    monkeypatch.setattr(S.sys, "frozen", True, raising=False)
    monkeypatch.setattr(S.sys, "executable", str(tmp_path / "dodsm.exe"))
    seen = {}

    def fake_run(cmd, **kw):
        seen.update(kw["env"])
        return SimpleNamespace(returncode=0, stdout=str(tmp_path / "x.lnk"), stderr="")

    S.create_shortcut(folder=tmp_path, run=fake_run)
    assert seen["DODSM_TARGET"] == str(tmp_path / "dodsm.exe") and seen["DODSM_ARGS"] == ""
