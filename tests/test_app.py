from fastapi.testclient import TestClient
from typer.testing import CliRunner

from dodsm import __version__
from dodsm.app import create_app
from dodsm.cli import app as cli_app


def test_dashboard_renders_with_token():
    app = create_app()
    r = TestClient(app).get("/")
    assert r.status_code == 200
    assert "DoD:S Server Manager" in r.text
    assert app.state.token in r.text


def test_health():
    r = TestClient(create_app()).get("/api/health")
    assert r.json() == {"status": "ok", "version": __version__}


def test_static_htmx_served():
    assert TestClient(create_app()).get("/static/htmx.min.js").status_code == 200


def test_cli_version():
    result = CliRunner().invoke(cli_app, ["version"])
    assert result.exit_code == 0
    assert __version__ in result.output
