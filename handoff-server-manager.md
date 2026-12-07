# Handoff: DoD:S Server Manager

Paste this whole file into a new chat to start work. It is self-contained.
Version 3, written 6 Dec 2026 after S1 passed (v1 and v2 are in handoffs/archive/). Plan doc: https://claude.ai/artifact/SUThX1LW8QVoJtTBhwov6y
The working folder is C:\dev\dods-server-manager (Windows, PowerShell). Repo: https://github.com/mrcuddlytiger/dods-server-manager (public, branch `main`).

## 0. Current state (read this first)

| Step | Status |
| --- | --- |
| Step 0, PC setup | Done: git, gh (logged in), uv, Python 3.12, Claude Code all work |
| B0, skeleton | Done, CI green (ruff, pytest, pip-licenses on Windows) |
| B1, SteamCMD + server install | **Done, verified 6 Dec 2026 on Andrew's PC:** clean install into `C:\TestServers\test1` gave both exes (launcher hash matches S1, cache and temp cleanup work) and `srcds_win64.exe` ran dod_flash at 66.6 fps. `uv run dodsm install --dir <folder>` downloads SteamCMD and installs app 232290 (retries once on the first-run `Missing configuration` failure). `src/dodsm/services/srcds64.py` gets `srcds_win64.exe` (existing copy, cache, existing TF2 server, else a confirmed ~10.5 GB TF2 download that is cleaned up); `dodsm install` calls it. Fake-SteamCMD tests pass. Progress is not in the UI yet |
| S1, hand test | **Passed.** 64-bit LAN server with Metamod 2 + RCBot2 alpha9 ran; a second PC saw it in the LAN list, joined and played against bots. Full notes: `docs/s1-notes.md` |
| B2, profiles and config | Done in services and CLI (`dodsm profile ...`), tests green. No web pages yet. |
| B2b, profile pages | Done, tested by Andrew |
| B2c, desktop window + tray | Done, tested by Andrew |
| B3, process control | Done and run against a real srcds_win64 on Andrew's PC (6 Dec 2026): start, port bound, kill then supervisor restart, stop. Lesson: srcds `-console` dies (`GetNumberOfConsoleInputEvents`, shows an Engine Error box) if its stdin/stdout are redirected; it must get its own hidden console (`CREATE_NO_WINDOW`, no redirection) and the log is read from `dod/console.log` (`-condebug`). motd and mapcycle belong in `dod/cfg/`. Not yet checked: tray Quit prompt, starting from the desktop app, LAN join. Graceful stop is a hook; B4 plugs in RCON `quit`. |
| B4, RCON and status | Done and run against real srcds on Andrew's PC (6 Dec 2026): own RCON client (multi-packet), A2S status, console page (SSE log + commands), `dodsm rcon`, graceful stop via RCON `quit` (1 s vs 3 s terminate). Lesson: srcds binds RCON (TCP) and queries to the LAN adapter IP, not 127.0.0.1, unless `-ip` is set; `services/netinfo.py` finds it. RCON password is auto-generated per profile into the OS keychain on first start. Not checked by Claude: how the console page looks. |
| B5, web UI + wizard | Built (6 Dec 2026): dashboard with live status cards (light, map, players), setup wizard steps 1-3 and 5 plus the LAN-only switch and the install/done pages (live progress, retry that resumes, join address, Steam join link). Tested with a fake installer and against real pages; the full real install from the wizard has NOT been run (it downloads about 2 GB). Bots step and firewall rule wait for B6/B7. Log viewer with filters not built yet. Andrew's first feedback (6 Dec): folder Browse buttons (done, native dialog via a tkinter subprocess; PyInstaller build must keep tkinter and handle `sys.executable`) and Start/Stop/Restart/Edit/Console buttons on each dashboard card (done). |
| Full wizard run (6 Dec 2026) | Drove the real web wizard (6 steps, CSRF) into C:\TestServers\wizard1: ~2 GB installed in about 2 minutes, server started, RCON worked, Metamod and RCBot2 verified loaded. FOUND AND FIXED a bug: the wizard's bot count was lost (profile and config.ini ended with 0 bots) because installing Metamod as a dependency re-synced the add-on list and dropped the pending RCBot2 settings; fixed in `addons._sync_profile`, test added, re-verified (max_bots 6). Not checked: a human actually joining and seeing bots. |
| UI overhaul (6 Dec 2026) | Andrew asked for a better-organised, slicker UI plus MOTD editor, map-list builder, bot controls and a command cheat sheet. DONE: new stylesheet, top nav, per-server header (status, address, Start/Stop) with Settings/Bots/Console tabs; Settings split into tabs (all fields still one form via the `form="main"` attribute, so saving is unchanged); MOTD editor (toolbar, sandboxed live preview, template); map rotation builder and start-map dropdown; Bots page (live count via `rcbotd config max_bots`, kick via `kickid`, 17 verified behaviour cvars saved in the profile (profile v3), roster editor for profiles/N.ini); command cheat sheet (66 commands checked with `help <cmd>` on a real server); dashboard intro and richer cards; wizard polish; console quick buttons and coloured log. Checked by screenshots in headless Edge and against a real server. FOUND AND FIXED: dashboard showed 'update available' on every card since B8 (`c.update` is dict.update in Jinja), backup names could collide within one clock tick. NOT DONE on purpose: wizard steps are not clickable and Network was not merged into Basics (changes the wizard flow), per-section save, header 'N servers running', local image hosting for the MOTD, a named `rcbotd addbot` (unreliable, see bots.py). UNVERIFIED in game: how the MOTD HTML renders in the DoD:S client, and the bot class numbering (follows RCBot2 and its cvar help). |
| Scope decision (6 Dec 2026) | Andrew decided the app stays **DoD:S only** (multi-game support was discussed and declined). Do not generalize. |
| Log viewer | Console page has text filter, 'problems only', pause and clear (client-side; page content tested, JS behavior not clicked through by Claude). |
| B6, add-ons | Done, run against real srcds on Andrew's PC (6 Dec 2026): pinned Metamod git1411 + RCBot2 alpha9 installed with SHA-256 checks into test1, `meta list` shows both, bots hold at the chosen count. SourceMod is opt-in with the disclaimer (UI checkbox, CLI prompt) and its map-voting switch; its download was deliberately NOT run (only HEAD requests, URL is live). Lessons: RCBot2 runs its own `config.ini` after `server.cfg`, so bot count (`max_bots`, with `min_bots -1`) and hard mode (`rcbot_supermode`) are patched into that file; RCBot2 has no global difficulty (per-bot profile files only), so profile v2 replaced `difficulty` with a `supermode` switch (migration included); an empty server hibernates, bots appear when the first player joins. Wizard has a Bots step. |
| B7, LAN-only and firewall | Built and tested with mocks plus real read-only checks (adapter list, rule status). The firewall rule itself has NOT been applied on Andrew's PC: it changes a security setting, so it is a button (UAC prompt) / `dodsm firewall apply` that Andrew presses himself. One netsh script, remoteip=LocalSubnet, UDP+TCP, removed on profile delete (best effort). Bind-to adapter picker, exposure warnings (LAN-only off, non-private bind, public adapter). Not verified: another PC joining with the rule in place; server absence from the public browser (sv_lan 1 was verified in S1). |
| B8, maps, schedules, backups | Done, run on Andrew's PC (6 Dec 2026): real update check against Steam (build 25338204, up to date), real daily restart on test1 (backup, graceful RCON restart, back up in 1 s), real backup/restore, real backup checked for the actual RCON password (absent). Maps: native file dialog adds a .bsp (VBSP check), only 9 stock maps exist (wizard list corrected). Daily restart waits up to an hour for human players. Update check runs once a day in the background; card shows 'update available'; `Update now` stops, backs up, validates, restarts. Custom-map download for players (FastDL) is NOT built. |
| B9, docs and 1.0 | README written from what was verified (install, wizard, daily use, firewall, SourceMod disclaimer, CLI, troubleshooting, file locations), docs/licenses.md covers add-ons, `dodsm shortcut [--start-menu]` creates a windowless Desktop/Start-menu shortcut (launch via pythonw verified; shortcut written to a temp folder only, Andrew runs the command himself), `python -m dodsm` entry. Not done: following the README on a clean PC. |
| B10, installer | Partly done (6 Dec 2026). DONE and tested here: PyInstaller one-folder bundle (`packaging/dodsm.spec`, 61 MB, `dodsm.exe` = window, `dodsmc.exe` = console CLI); the packaged exe was run and checked for the window, pages, static files, folder dialog (fixed a missing `tkinter.filedialog`), keychain, and start/rcon/verify/stop of the real test1 server. Inno Setup 6.7.3 installed with Andrew's OK; `packaging/build.ps1` builds `packaging/dist-installer/DoDS-Server-Manager-Setup-0.1.0.exe` (30.8 MB, per-user, no admin). Silent install to a temp folder, launch of the installed app, and uninstall were tested on this PC: 1189 files, app healthy, uninstall clean, profiles untouched. Bug found by that test: a colon in the Start-menu folder/shortcut name (`DoD:S`) made setup abort; names are now `DoD-S Server Manager`. The setup.exe is gitignored: copy it to other PCs by hand. NOT DONE: running the setup.exe on a separate clean PC or Windows Sandbox (SmartScreen/Defender prompts, full wizard from nothing), Defender/SmartScreen behaviour, code signing, tray Quit prompt and window hide-to-tray inside the packaged exe. |

The web UI is only the B0 skeleton (empty dashboard). Run it with `uv run dodsm ui`.
Andrew's `C:\TestServers` is empty on purpose: the test servers were deleted so the wizard is
tested from a clean machine. His Steam library still has Team Fortress 2 (the game) installed;
it is not needed.

**Next task: B2 (profiles and config).** (B1 background:) The Windows DoD:S server (app 232290) only ships a 32-bit `srcds.exe`.
The 64-bit launcher `srcds_win64.exe` exists only in the TF2 dedicated server (app 232250). The
app must obtain it on the user's PC. **Decided: do not redistribute it** (Valve's Steam Subscriber
Agreement licenses, does not sell, and I found no redistribution right; the repo is public).
Plan: check an app cache folder, then an existing TF2 server install, else download app 232250
into a temporary folder with SteamCMD (about 10.5 GB download, 14 GB disk; anonymous
`download_depot` of the small Windows depot fails with "No subscription"), copy out
`srcds_win64.exe`, delete the rest, cache the file. The wizard must warn about the size first and
explain why. Then continue with B2 (profiles and config).

**Verified add-on set (64-bit, from S1):**
- Metamod:Source **2.0.0-git1411**: `https://mms.alliedmods.net/mmsdrop/2.0/mmsource-2.0.0-git1411-windows.zip`, SHA-256 `d29a4aa23144b2a073a09f05efd1b6b1613f4a284ef76f7be7e28feae0f1c07e`.
  Builds git1460 and newer (to git1494) are rejected by RCBot2 (`Older Metamod version required (14 < 18)`).
- RCBot2 **v2.0-alpha9**: `https://github.com/APGRoboCop/rcbot2/releases/download/v2.0-alpha9/rcbot2alpha9.zip`, SHA-256 `24c380fe864a5e8a1d15d76ed0440d1eb457e59ebf1a73dcd21037c4250dc0d3` (includes DoD:S waypoints).
- Extract both into `<server>\dod\`. Launch from the server folder:
  `srcds_win64.exe -console -game dod +sv_lan 1 +maxplayers 24 +map dod_flash +map dod_avalanche`
  (two `+map` entries: Metamod only activates after a map change). Put `rcbotd addbot` in
  `dod/cfg/server.cfg`; `autoexec.cfg` runs too early. Verify with `meta list`.
- **SourceMod is optional and off by default** (decided 6 Dec 2026): Defender quarantined build
  1.12.0-git7264 as `Trojan:Win32/Suschil!rfn` (VirusTotal 6/52, all generic names). The app never
  downloads it unless the user explicitly adds it, and the add dialog (UI and CLI) shows a
  disclaimer first: the file may be flagged by antivirus, may be a false positive, the user
  decides, and the app never adds Defender exclusions. Nothing in the default wizard path needs it.

**Working rules from Andrew:** explain steps plainly (he is new to GitHub and game servers); ask
before downloads of several GB and before changing security settings (no Defender exclusions); do
the git commits and pushes for him; report faithfully, including failures. Tool notes: Windows
PowerShell 5.1 (`Set-Content -Encoding utf8` writes a BOM that breaks pyproject.toml; use
`[IO.File]::WriteAllText` with `UTF8Encoding $false`); `Remove-Item` of the top-level
`C:\TestServers` folder is blocked, delete its contents instead.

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
| Desktop app | **Decided 6 Dec 2026:** a real desktop app. Native window via `pywebview` (BSD, WebView2) showing the same local FastAPI + Jinja2/htmx UI; no browser tab. C++ and Qt rejected (full rewrite, licensing); Go stays the fallback. |
| Packaging | PyInstaller bundle plus an Inno Setup installer (Start menu, shortcut, uninstaller), built last (B10). Tray icon only if its license passes the permissive-only rule. Code signing waits. |
| Version 1 scope | LAN only. Servers run on the same PC as the manager. Public servers, remote access and Linux come later. |
| Server build | 64-bit DoD:S dedicated server |
| Add-ons in v1 | Metamod:Source and RCBot2 + waypoints by default; SourceMod only as an explicit opt-in behind a disclaimer (map-voting switch). No stats, ban managers or anti-cheat. |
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

64-bit findings. **S1 corrected the web research:**
- "64-bit binaries launch automatically" is wrong on Windows. `srcds.exe` is 32-bit (WOW64). The
  64-bit launcher `srcds_win64.exe` is not in app 232290; it comes from the TF2 server (Valve
  issue #7057). `steam_api64.dll` is already in `bin\x64`.
- RCBot2 v2.0-alpha9 (3 Dec 2026) works on the 64-bit server and has many DoD:S fixes. Open
  issue #60 "[DODS] Bots spawn with no objectives" was not seen in a short test on dod_avalanche.
- RCBot2 needs Metamod:Source 2.x (1.12 or older cannot work), and not too new: see the pinned
  git1411 build in section 0.
- SourceMod 1.12 is stable with 64-bit support. rockthevote, nominations and mapchooser ship in
  addons/sourcemod/plugins/disabled; enable by moving them up into plugins/.
- Cloud sessions cannot reach Steam: every install test runs on Andrew's PC.

Verified in S1: a `+sv_lan 1` server needs no game server token to start or be joined; the
server still makes an outbound HTTPS connection to Valve. Not yet verified: which Linux packages
SteamCMD/srcds need, and the SourceMod download (see the Defender note in section 0).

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

**B2b. Profile pages.** Dashboard lists profiles; create, edit, copy, delete forms; raw extra-cfg editor; set RCON password (keychain).
Done when: everything `dodsm profile ...` does works from the UI.

**B2c. Desktop window.** `dodsm ui` (and a new `dodsm app`) opens a pywebview window instead of the browser; single instance; clean shutdown. **Decided 6 Dec 2026:** closing the window hides it to a tray icon and servers keep running; only the tray menu's Quit stops the app (it asks before stopping running servers). Tray library: pystray is LGPL-3, which is a gray area under permissive-only; check infi.systray (MIT) or a small ctypes Shell_NotifyIcon wrapper first.
Done when: the app opens in its own window with no address bar.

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
bot count and difficulty settings; drop-in folder for waypoint files; SourceMod is an opt-in extra: not in the default or wizard path, installed only after the user accepts the antivirus disclaimer; its map-voting switch lives there.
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
start shortcut for Windows, licenses folder.
Done when: following the README on Andrew's PC sets up a LAN server with bots his other PCs can join.

**B10. Installer.** PyInstaller bundle, Inno Setup installer, app icon, optional tray icon. Check Defender/SmartScreen behavior on a clean PC.
Done when: Andrew installs from a setup exe on a clean PC, launches from the Start menu, and sets up a server with no Python or uv installed. Linux and signing come later.

## 9. Test plan

| Level | Covers | When |
| --- | --- | --- |
| Unit (pytest) | config writers, profile model and migrations, launch args, RCON packet codec | every push |
| Service tests | process control against a fake srcds script; RCON against a stub server | every push |
| Web tests | FastAPI TestClient for every page and API route, CSRF token checks | every push |
| License check | pip-licenses fails on GPL/AGPL runtime deps | every push |
| Real install | Andrew's Windows PC: install, add-ons, bots playing, LAN-only join from another of his PCs (he has four Windows PCs and one Linux) | before each release |

## 10. Open questions (settle early)

Answered by S1: RCBot2 alpha9 plays on 64-bit DoD:S with Metamod 2.0 git1411 (without SourceMod);
the 64-bit launcher is `srcds_win64.exe` from the TF2 server; a 32-bit server also still runs
with `srcds.exe` (not needed); `sv_lan 1` needs no token. Still open:
1. SourceMod (opt-in, so no longer blocking): is the Defender/VirusTotal detection of build git7264 a false positive? Try another
   build, or find which file inside the zip is flagged. Needed for the map-voting switch only.
2. Does a newer Metamod 2.0 build or a newer RCBot2 release fix the `14 < 18` rejection of
   git1460+? Recheck before bumping the catalog.
3. Any DoD:S bot problems over a longer play session (RCBot2 issue #60)?
4. B1: best way to obtain `srcds_win64.exe` without a 14 GB download (decided: no redistribution).

Settled 30 Nov 2026: 64-bit servers; Windows only, LAN only, servers on the same PC for v1; public
GitHub repo. Linux packages and remote web-UI access wait for a wider release.

## 11. First step

Step 0, B0 and S1 are done and B1 is partly done (section 0). Finish B1 by adding the
`srcds_win64.exe` acquisition described in section 0, with tests (fake SteamCMD, as in
`tests/test_install.py`), then commit and push. Then B2. Test for real on Andrew's PC, from the
now-empty `C:\TestServers`.
