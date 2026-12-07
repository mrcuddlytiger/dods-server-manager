from dodsm.services import winproc as W


def test_hides_windows_as_they_appear_then_stops_when_quiet():
    now = [0.0]
    shown = {1.0: [11], 1.5: [11, 12]}  # srcds draws a window, then a second one
    hidden: list[int] = []

    def windows(pid):
        return shown.get(round(now[0], 1), [])

    def sleep(s):
        now[0] += 0.5

    n = W.hide_windows_of(
        42, timeout=30, interval=0.5, settle=2.0, windows=windows, hide=hidden.append,
        sleep=sleep, clock=lambda: now[0], alive=lambda pid: True,
    )  # fmt: skip
    assert hidden == [11, 11, 12] and n == 3
    assert now[0] < 6  # stopped a little after the last window, not at the 30 s timeout


def test_gives_up_at_the_timeout_and_when_the_process_dies():
    now = [0.0]

    def sleep(s):
        now[0] += 1

    assert W.hide_windows_of(1, timeout=5, windows=lambda p: [], hide=lambda h: None, sleep=sleep,
                             clock=lambda: now[0], alive=lambda p: True) == 0  # fmt: skip
    assert now[0] >= 5
    now[0] = 0
    assert W.hide_windows_of(1, timeout=50, windows=lambda p: [], hide=lambda h: None, sleep=sleep,
                             clock=lambda: now[0], alive=lambda p: False) == 0  # fmt: skip
    assert now[0] == 0  # the process was already gone


def test_no_window_flag_is_applied_to_external_programs(tmp_path):
    from types import SimpleNamespace

    from dodsm.services import firewall as F
    from dodsm.services.profiles import Profile

    seen = {}

    def fake_run(cmd, **kw):
        seen.update(kw)
        return SimpleNamespace(returncode=0, stdout="Rule Name: x", stderr="")

    F.rule_exists(Profile(name="a", install_dir=tmp_path), run=fake_run)
    assert seen["creationflags"] == W.NO_WINDOW
