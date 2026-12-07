from types import SimpleNamespace

from dodsm.services import dialogs as D


def capture(monkeypatch, frozen):
    seen = {}
    monkeypatch.setattr(D.sys, "frozen", frozen, raising=False)
    monkeypatch.setattr(D.sys, "executable", "APP.exe")

    def fake_run(cmd, **kw):
        seen["cmd"] = cmd
        return SimpleNamespace(stdout="C:/picked\n")

    monkeypatch.setattr(D.subprocess, "run", fake_run)
    return seen


def test_source_run_uses_python_isolated(monkeypatch):
    seen = capture(monkeypatch, frozen=False)
    assert D.pick_folder("", "T") == "C:\picked" or D.pick_folder("", "T") == "C:/picked"
    assert seen["cmd"][:3] == ["APP.exe", "-I", "-c"]


def test_packaged_app_reruns_itself_with_the_dialog_flag(monkeypatch):
    seen = capture(monkeypatch, frozen=True)
    D.pick_file("", "Maps", "*.bsp")
    assert seen["cmd"][:3] == ["APP.exe", "--dodsm-dialog", "file"]
    assert "-c" not in seen["cmd"]
