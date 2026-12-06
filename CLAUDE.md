# DoD:S Server Manager

Installs and runs Day of Defeat: Source dedicated servers. Python 3.12, FastAPI,
Jinja2 + htmx web UI, Typer CLI.

## Rules
- All logic lives in src/dodsm/services/; web routes and CLI commands are thin wrappers.
- The web UI binds to 127.0.0.1 only unless the user enables remote access; every
  state-changing request needs the session token (CSRF protection).
- Never store secrets in profile files; RCON passwords and tokens go in the OS keychain.
- Never shell out with string-built commands; pass argument lists to subprocess.
- Only permissive dependencies. Do not add GPL/AGPL runtime packages (pip-licenses in CI).
  Record every new dependency and its license in docs/licenses.md.
- Keep the UI server-rendered (Jinja2 + htmx). No frontend build step. This keeps a
  future Go rewrite cheap.
- Profiles are versioned JSON validated by pydantic; changing them needs a migration.
- Version 1 targets Windows only, but keep code portable: pathlib and platformdirs, no hard-coded paths.
- Before finishing: uv run ruff check, uv run pytest. Rerun only failing tests while fixing.

## Commands
- Run: uv run dodsm ui   (opens the browser)
- CLI: uv run dodsm --help
- Tests: uv run pytest

The full plan is in handoff-server-manager.md.

## Desktop app
The product is a desktop app: a pywebview window around the local web UI, installed with
an Inno Setup installer built from a PyInstaller bundle. Keep the UI server-rendered; the
window is only a shell. Add pywebview and PyInstaller to docs/licenses.md when adopted.
