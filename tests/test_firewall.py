from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from dodsm.app import create_app
from dodsm.services import firewall as F
from dodsm.services import netinfo
from dodsm.services.process import ProcessManager, python_fake_command
from dodsm.services.profiles import Profile, ProfileStore


def prof(tmp_path, **kw):
    return Profile(name="lan1", install_dir=tmp_path / "s", game_port=27016, **kw)


def test_script_is_local_subnet_only_and_both_protocols(tmp_path):
    s = F.add_script(prof(tmp_path))
    assert s.count("remoteip=LocalSubnet") == 2
    assert "protocol=UDP localport=27016" in s and "protocol=TCP localport=27016" in s
    assert "name=dodsm-lan1-udp" in s and "dir=in action=allow" in s
    assert "delete rule name=dodsm-lan1-tcp" in F.delete_script(prof(tmp_path))


def test_rule_exists_reads_netsh_output(tmp_path):
    def fake(found):
        def run(cmd, **kw):
            assert cmd[:5] == ["netsh", "advfirewall", "firewall", "show", "rule"]
            ok = found or "udp" not in cmd[-1]
            return SimpleNamespace(
                returncode=0 if ok else 1, stdout="Rule Name: x" if ok else "No rules match"
            )

        return run

    assert F.rule_exists(prof(tmp_path), fake(True)) is True
    assert F.rule_exists(prof(tmp_path), fake(False)) is False

    def broken(cmd, **kw):
        raise OSError("no netsh")

    assert F.rule_exists(prof(tmp_path), broken) is None


def test_apply_replaces_existing_rule_with_one_prompt_each(tmp_path, monkeypatch):
    monkeypatch.setattr(F, "rule_exists", lambda p, run=None: True)
    scripts = []
    F.apply_rule(prof(tmp_path), lambda s: scripts.append(s) or 0)
    assert "delete rule" in scripts[0] and "add rule" in scripts[1]


def test_apply_failure_is_a_clear_error(tmp_path, monkeypatch):
    monkeypatch.setattr(F, "rule_exists", lambda p, run=None: False)
    with pytest.raises(F.FirewallError, match="could not add"):
        F.apply_rule(prof(tmp_path), lambda s: 1)


def test_cleanup_on_delete(tmp_path, monkeypatch):
    p = prof(tmp_path)
    monkeypatch.setattr(F, "rule_exists", lambda p, run=None: False)
    assert F.cleanup_on_delete(p, lambda s: pytest.fail("no rule, no prompt")) == ""
    monkeypatch.setattr(F, "rule_exists", lambda p, run=None: True)
    assert F.cleanup_on_delete(p, lambda s: 0) == ""
    assert "could not be removed" in F.cleanup_on_delete(p, lambda s: 1)


def test_exposure_warnings(tmp_path, monkeypatch):
    monkeypatch.setattr(F, "lan_interfaces", lambda: [("Ethernet", "10.0.0.5")])
    assert F.exposure_warnings(prof(tmp_path)) == []
    assert "LAN only is off" in F.exposure_warnings(prof(tmp_path, lan_only=False))[0]
    assert "not a private" in F.exposure_warnings(prof(tmp_path, bind_ip="8.8.8.8"))[0]
    monkeypatch.setattr(F, "lan_interfaces", lambda: [("Wi-Fi", "10.0.0.5"), ("WAN", "81.2.3.4")])
    assert "public IP address" in F.exposure_warnings(prof(tmp_path))[0]
    assert F.exposure_warnings(prof(tmp_path, bind_ip="10.0.0.5")) == []


def test_private_detection():
    assert netinfo.is_private("192.168.1.9") and not netinfo.is_private("1.1.1.1")
    assert not netinfo.is_private("garbage")


def test_firewall_pages_and_delete_cleanup(tmp_path, monkeypatch):
    prompts = []
    monkeypatch.setattr(F, "run_elevated_netsh_script", lambda s: prompts.append(s) or 0)
    # the route code calls apply_rule/delete_rule with their default elevator, so patch those
    state = {"rule": False}
    monkeypatch.setattr(F, "rule_exists", lambda p, run=None: state["rule"])
    from dodsm.web.routes import profiles as profile_routes

    monkeypatch.setattr(profile_routes, "rule_exists", lambda p: state["rule"])
    monkeypatch.setattr(
        F, "apply_rule", lambda p, elevate=None: (prompts.append("add"), state.update(rule=True))
    )
    monkeypatch.setattr(
        F, "delete_rule", lambda p, elevate=None: (prompts.append("del"), state.update(rule=False))
    )
    mgr = ProcessManager(tmp_path / "d", command_for=python_fake_command)
    app = create_app(ProfileStore(tmp_path / "p"), mgr)
    app.state.profiles.create(prof(tmp_path))
    c = TestClient(app, follow_redirects=False)
    tok = {"csrf": app.state.token}
    assert "not added" in c.get("/profiles/lan1").text
    assert c.post("/profiles/lan1/firewall/add", data=tok).status_code == 303
    assert "in place" in c.get("/profiles/lan1").text
    assert c.post("/profiles/lan1/firewall/add", data={"csrf": "x"}).status_code == 403
    assert c.post("/profiles/lan1/firewall/explode", data=tok).status_code == 404
    c.post("/profiles/lan1/delete", data=tok)
    assert prompts == ["add", "del"] and app.state.profiles.list() == []
    assert TestClient(app).get("/profiles/new").status_code == 200
