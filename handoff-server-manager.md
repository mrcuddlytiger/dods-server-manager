# Handoff: DoD:S Server Manager

Paste this whole file into a new chat to start work. It is self-contained.
Version 2, written 1 Dec 2026 after Andrew's plan review (v1 is in handoffs/archive/). Plan doc: https://claude.ai/artifact/SUThX1LW8QVoJtTBhwov6y

## 1. Goal

A simple app that installs, configures, runs and manages Day of Defeat: Source (DoD:S) dedicated
servers, for people who find srcds setup painful. Key feature: a one-switch **LAN-only** server that
only players on your local network can see and join.

It is a **standalone product**. It does not depend on the Bot Studio waypoint editor, and Bot Studio
does not depend on it. It can install RCBot2 like any other add-on.

Version 1 is for Andrew's own Windows PC and home network; a wider release comes later if it proves useful.
Andrew is new to GitHub and to running game servers: explain each step plainly and do the git mechanics for him.

## 2. Decisions already made

| Topic | Decision |
| --- | --- |
| Language | Python 3.12, managed with uv |
| Backend | FastAPI on Uvicorn, bound to 127.0.0.1 by default |
| UI | Local web UI: server-rendered Jinja2 templates + htmx, no JavaScript build step. Live console and logs over Server-Sent Events. The app opens the browser on start. |
| CLI | Typer, sharing the same service layer as the web UI (`dodsm ...`) |
| Fallback | If Python proves a poor fit (packaging, performance), rewrite the backend in Go with the same HTML templates and htmx embedded. Keep the UI server-rendered so this stays cheap. |
| Platforms | Windows only for version 1. Linux waits until a wider release. |
| Packaging | Version 1 runs from source with uv. A PyInstaller Windows build with a tray icon waits for a wider release. |
| Version 1 scope | LAN only. Servers run on the same PC as the manager. Public servers, remote access and Linux come later. |
| Server build | 64-bit DoD:S dedicated server |
| Add-ons in v1 | Metamod:Source, SourceMod (optional map-voting switch), RCBot2 + waypoints. No stats, ban managers or anti-cheat. |
| Code home | Public GitHub repo in Andrew's account. Built on his Windows PC with Claude Code in a terminal, in a folder he makes. |
| License | MIT for our code; only permissive dependencies (table below) |
| Working names | "DoD:S Server Manager", CLI `dodsm`. Easy to rename before release. |

## 3. Key facts

Verified from hosting guides (ZAP-Hosting Linux and Windows DoD:S guides) and the
lacledeslan/gamesvr-dods Docker image page; confirm on a clean machine in B1:
- Install: SteamCMD with anonymous login, app **232290**:
  `steamcmd +force_install_dir <dir> +login anonymous +app_update 232290 validate +quit`
- Launch (Linux): `./srcds_run -console -game dod +maxplayers 24 +map dod_avalanche`
  (Windows: `srcds.exe -console -game dod ...`). `+sv_setsteamaccount <token>` for public servers.
- LAN mode: `+sv_lan 1` (the Docker image's example uses it).
- Ports: Windows guide opens 27015–27020 TCP/UDP; 27015 is the default game port.
- RCBot2 is a Metamod:Source plugin; check it loaded with `rcbotd` in the server console. Its
  waypoints go in `rcbot2/waypoints/dod/<map>.rcw`. It supports DoD:S.
- Metamod:Source is checked with `meta list`, SourceMod with `sm version`.

64-bit findings (web research, 1 Dec 2026; verify in S1):
- Valve's Feb 2025 update added 64-bit DoD:S; 64-bit binaries launch automatically on a 64-bit OS.
  The old 32-bit RCBot2 (1.7 beta 6) does not work with it.
- RCBot2 v2.0-alpha8 (github.com/APGRoboCop/rcbot2/releases) ships x86 and x64 and lists DoD:S x64
  support, but calls itself a prototype not fully tested since the 2025 updates. Early 2025 reports:
  bots loaded but could not read waypoints. No recent confirmation of a fix.
- RCBot2 alpha8 needs Metamod:Source 2.x (dev branch); stable 1.12 will not load it.
- SourceMod 1.12 is stable with 64-bit support. rockthevote, nominations and mapchooser ship in
  addons/sourcemod/plugins/disabled; enable by moving them up into plugins/.
- Cloud sessions cannot reach Steam: every install test runs on Andrew's PC.

Not yet verified (open questions below): whether a LAN-only server needs a game server token,
which Linux packages SteamCMD/srcds need (likely 32-bit libraries), and the official download
endpoints to use for Metamod:Source and SourceMod builds.

## 4. Dependency licenses (checked on PyPI/npm, 1 Dec 2026)

| Package | Use | License |
| --- | --- | --- |
| fastapi | web app | MIT |
| uvicorn | server | BSD-3-Clause |
| pydantic | models, validation | MIT |
| jinja2 | templates | BSD-3-Clause |
| htmx (vendored JS) | UI interactions | 0BSD |
| sse-starlette | live console/logs | BSD-3-Clause |
| typer | CLI | MIT |
| httpx | downloads | BSD-3-Clause |
| psutil | process control | BSD-3-Clause |
| keyring | RCON passwords in the OS keychain | MIT |
| platformdirs | config/data paths | MIT |
| python-a2s | server query (players, map) | MIT |
| pyinstaller (build only) | Windows packaging | GPLv2+ with an exception that allows distributing built apps under any license |

**Do not use** the `rcon` PyPI package (GPLv3). Write our own Source RCON client; the protocol is small.
Run `pip-licenses` in CI and fail on any GPL/AGPL runtime dependency.

## 5. Repository layout

```text
dods-server-manager/
  CLAUDE.md, README.md, LICENSE (MIT), pyproject.toml, uv.lock
  src/dodsm/
    app.py            FastAPI app factory, auth token, routes registration
    cli.py            Typer CLI
    services/         steamcmd.py install.py profiles.py config.py process.py rcon.py
                      query.py addons.py firewall.py maps.py schedule.py backup.py
    models/           pydantic models: Profile, AddonSpec, ServerStatus
    web/
      routes/         dashboard, servers, console, logs, settings
      templates/      Jinja2 (base, dashboard, server, forms, partials for htmx)
      static/         htmx.min.js, css
    data/             default server.cfg templates, add-on catalog (versions + URLs + hashes)
  tests/              pytest; fake srcds process; RCON server stub
  docs/               user guide, licenses.md, architecture.md
  .github/workflows/  lint (ruff), tests, pip-licenses on Windows
```

## 6. CLAUDE.md (put in the repository root first)

```markdown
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
```

## 7. Interfaces

**Server profile (`<name>.json` in the app's config directory):**

```json
{
  "version": 1, "name": "lan-night",
  "install_dir": "D:/dods/lan-night",
  "game_port": 27015, "bind_ip": "192.168.1.20",
  "lan_only": true, "max_players": 24,
  "start_map": "dod_avalanche", "mapcycle": ["dod_avalanche", "dod_anzio", "dod_flash"],
  "hostname": "Andrew's LAN", "rcon_secret": "keyring:dodsm/lan-night",
  "addons": [ { "name": "metamod", "version": "pinned" }, { "name": "sourcemod", "version": "pinned" },
              { "name": "rcbot2", "version": "pinned", "bots": 12, "difficulty": 2 } ],
  "restart": { "auto_on_crash": true, "daily_at": "05:00" },
  "extra_cfg": "",
  "extra_args": []
}
```

**CLI:** `dodsm install <profile>`, `dodsm update <profile>`, `dodsm start|stop|restart <profile>`,
`dodsm status`, `dodsm rcon <profile> "<command>"`, `dodsm logs <profile> --follow`,
`dodsm addon install <profile> rcbot2`, `dodsm maps add <profile> <file.bsp>`,
`dodsm firewall apply <profile>`, `dodsm ui`.

**HTTP:** HTML pages for the UI plus a small JSON API under `/api` (status, start, stop, rcon)
so other tools (for example a bot test harness) can drive servers.

## 8. Milestones (do them in order)

**Step 0. Set up Andrew's PC.** Done together in a terminal, explaining each command:
GitHub account; Git for Windows + `git config --global user.name/user.email`; GitHub CLI
(`winget install GitHub.cli`, `gh auth login`); uv + `uv python install 3.12`; Claude Code;
a folder such as `C:\dev\dods-server-manager` with a public repo made by `gh repo create`.
Done when: `git --version`, `gh auth status`, `uv --version`, `claude --version` work and the empty repo is on GitHub.

**S1. Hand test: 64-bit server and add-ons.** Install SteamCMD and app 232290 into a test folder,
launch with `+sv_lan 1` and note which executable runs (64-bit). Add Metamod:Source 2.x dev,
SourceMod 1.12, RCBot2 v2.0-alpha8 x64 and DoD:S waypoints; check `meta list`, `sm version`, `rcbotd`.
Add bots; check they spawn, follow waypoints and capture flags on 2-3 maps; join from another PC.
Write down every step, version, path and problem.
Done when: bots play a full round on a 64-bit LAN server and another PC can join. The notes become
B1's and B6's checklists and the pinned add-on set. If RCBot2 fails on 64-bit, stop and ask Andrew:
wait for a fix, or fall back to a 32-bit server if Steam still offers one.

**B0. Skeleton.** uv project, FastAPI app with a dashboard page, Typer CLI, ruff, pytest,
pip-licenses, GitHub Actions on Windows, CLAUDE.md.
Done when: `dodsm ui` opens a page in the browser on Andrew's PC and CI is green.

**B1. SteamCMD and server install.** Download and unpack SteamCMD following the S1 notes; install,
update and validate app 232290 into a profile's folder; progress streamed to the UI; clear messages for
common failures (Steam blocked by a firewall or antivirus, low disk space, folder in use).
Done when: a fresh folder on Andrew's PC gets a launchable 64-bit DoD:S server through the app.

**B2. Profiles and config.** Pydantic Profile model, create/edit/copy/delete; write server.cfg,
mapcycle.txt, motd and the launch arguments from the profile; raw editor for extra cfg lines.
Done when: changing a setting in a profile is reflected in the files and launch line, covered by tests.

**B3. Process control.** Start, stop (graceful `quit` over RCON, then kill), restart; crash detection
and auto-restart; port-in-use detection; logs captured to rotating files; several profiles running at once.
Done when: two servers run side by side, and killing one restarts it automatically.

**B4. RCON and status.** Own Source RCON client (auth, multi-packet responses); A2S query for map and
players; live console page with command history over SSE.
Done when: commands and replies work from both the UI and `dodsm rcon`.

**B5. Web UI.** Dashboard with a card per server (status light, map, players), server page with
settings forms, console, log viewer with filters, start/stop buttons; clear error messages.
**First-run setup wizard** (shown automatically when no server exists, and from a "New server" button):
1. Welcome: explains what will be downloaded (SteamCMD, DoD:S dedicated server app 232290, about
   how much disk space) and checks free space and that the PC can reach Steam.
2. Folder: pick where the server goes (default under the user's documents; warns about paths with
   spaces or OneDrive-synced folders).
3. Basics: server name, max players, starting map, RCON password (generated, stored in the keychain).
4. Network: "LAN only" on by default; picks the LAN interface; explains the firewall rule.
5. Bots: add RCBot2 bots (on/off, count, difficulty).
6. Review and Install: one button runs, with live progress and a log: download SteamCMD, install
   app 232290, install Metamod:Source + SourceMod (+ RCBot2 and waypoints if chosen), write configs,
   apply the firewall rule, first launch, then verify (`meta list`, `sm version`, `rcbotd`, A2S query).
7. Done: shows the address to join (e.g. 192.168.1.20:27015), a "Start server" button and a
   "Launch DoD:S and join" button (`steam://connect/<ip>:<port>`).
The wizard is a thin UI over the same services as the CLI (`dodsm new --wizard` asks the same
questions in the terminal). Every step is resumable: if a download fails or the app closes, rerunning
picks up where it stopped. B5 builds the wizard with steps 1–3, 6 and 7 working; steps 4 and 5 are
wired up as B6 and B7 land.
Done when: a person who has never run srcds sets up and starts a server using only the UI.
Wizard done when (after B7): on a clean Windows PC with nothing pre-installed, the wizard alone gets a
LAN-only server with bots running and joinable from another PC on the network, in under 15 minutes
plus download time, with no manual steps.

**B6. Add-ons.** Catalog of the Metamod:Source, SourceMod and RCBot2 builds proven in S1 (version,
URL, SHA-256); install, update, remove; verify loaded with `meta list`, `sm version`, `rcbotd`; RCBot2
bot count and difficulty settings; drop-in folder for waypoint files; switch for SourceMod map voting.
Done when: a fresh server gets all three add-ons installed and verified with one click.

**B7. LAN-only mode and firewall.** `sv_lan 1`; `-ip` bind to the chosen LAN interface (pick from
detected interfaces); Windows rule via `netsh advfirewall firewall add rule ... remoteip=LocalSubnet`
for the game port (UDP and TCP), removed cleanly when the profile is deleted; warn if the port is
reachable from outside. Public mode, port forwarding and the game server token wait for a later version.
Done when: another PC on the LAN can join, the server is absent from the public server browser,
and the firewall rule only allows the local subnet.

**B8. Maps, schedules, backups.** Add custom maps (upload in UI or CLI), map list validation,
scheduled restarts and update checks, config backups and restore.
Done when: a custom map added through the UI appears in the map cycle and loads.

**B9. Docs and version 1.0.** README that takes Andrew from a fresh clone to a running server, a
start shortcut for Windows, licenses folder. Later, for a wider release: PyInstaller Windows build
with a tray icon, Linux support and packaging.
Done when: following the README on Andrew's PC sets up a LAN server with bots his other PCs can join.

## 9. Test plan

| Level | Covers | When |
| --- | --- | --- |
| Unit (pytest) | config writers, profile model and migrations, launch args, RCON packet codec | every push |
| Service tests | process control against a fake srcds script; RCON against a stub server | every push |
| Web tests | FastAPI TestClient for every page and API route, CSRF token checks | every push |
| License check | pip-licenses fails on GPL/AGPL runtime deps | every push |
| Real install | Andrew's Windows PC: install, add-ons, bots playing, LAN-only join from another of his PCs (he has four Windows PCs and one Linux) | before each release |

## 10. Open questions (settle early)

1. Does RCBot2 v2.0-alpha8 x64 read waypoints and play properly on 64-bit DoD:S, with Metamod 2.x and
   SourceMod 1.12 loaded together? S1.
2. Which executable starts the 64-bit server on Windows, and can a 32-bit server still be run if bots
   need it? S1.
3. Does a LAN-only (`sv_lan 1`) server need a game server token? S1.
4. Stable download links for Metamod 2.x dev builds, SourceMod and RCBot2 releases, so the catalog can
   pin them with hashes. B6.

Settled 30 Nov 2026: 64-bit servers; Windows only, LAN only, servers on the same PC for v1; public
GitHub repo. Linux packages and remote web-UI access wait for a wider release.

## 11. First step

Do Step 0 with Andrew in a terminal on his PC, then the S1 hand test. Start B0 only once S1 shows
which add-on versions work on 64-bit.
