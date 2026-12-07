# DoD:S Server Manager

Installs, configures and runs **Day of Defeat: Source** dedicated servers on your Windows PC,
from a normal desktop window. Its main feature is a one-switch **LAN-only** server that only
players on your home network can see and join, with optional bots.

> Version 1.0 targets **Windows 10/11 (64-bit)** and servers on the same PC. It runs from source
> with `uv` for now; a one-click installer comes later.

## What you need

- Windows 10 or 11, 64-bit.
- About **12 GB of free disk space** (the server itself is about 2 GB).
- **First time only:** the 64-bit server launcher (`srcds_win64.exe`) is only distributed inside
  Valve's Team Fortress 2 dedicated server. If it is not already on your PC, the app downloads that
  server (about **10.5 GB**, up to 14 GB of disk while it works), copies out the one file it needs,
  deletes the rest and keeps the file for next time. The setup wizard explains this and asks first.
  If you already have a TF2 dedicated server installed, the app finds and reuses it.
- A Steam account is **not** needed. Everything downloads anonymously.

## Install

Open PowerShell and run:

```powershell
winget install --id Git.Git
winget install --id astral-sh.uv
```

Close and reopen PowerShell, then:

```powershell
git clone https://github.com/mrcuddlytiger/dods-server-manager.git
cd dods-server-manager
uv sync
uv run dodsm shortcut --start-menu      # optional: adds a Start-menu entry
uv run dodsm app                         # opens the app window
```

(`uv sync` downloads Python 3.12 and everything else the app needs, into the project folder.)

## Set up your first server

Click **Set up your first server**. The wizard has six steps:

1. **Welcome** - checks free disk space and that Steam can be reached, and explains the downloads.
2. **Name and folder** - use **Browse...** to pick where the server goes. Avoid OneDrive folders.
3. **Basics** - the server name players see, max players and the starting map.
4. **Network** - **LAN only** is on by default, so only players on your network can see and join.
5. **Bots** - optional computer players (RCBot2): how many, and a hard mode.
6. **Review and install** - one button. Progress is shown live. If something fails, the page says why
   in plain words and **Try again** picks up where it stopped.

When it finishes you get the address to join (for example `192.168.1.20:27015`), a **Start server**
button and a **Launch DoD:S and join** link.

## Joining

- **Same PC or another PC on your network:** in DoD:S open the console and type
  `connect 192.168.1.20:27015` (use the address the app shows), or press **Launch DoD:S and join**.
- LAN-only servers do **not** appear in the public server list. In Steam, look under
  *View > Game Servers > LAN*.
- An empty server sleeps to save CPU, so bots appear when the first player joins.

## Everyday use

**Dashboard.** An intro, then one card per server: status, the address to join (with a Copy button),
the current map, players and bots, and buttons: **Start / Stop / Restart**, **Settings**, **Bots**, **Console**.

**Every server has three tabs:** **Settings**, **Bots** and **Console**.

**Settings** has its own tabs (everything about one server, one **Save settings** button):

- Settings: name, folder, port, network adapter, max players, LAN-only, maps and map cycle, message
  of the day, raw extra `server.cfg` lines and extra launch arguments, RCON password (kept in the
  Windows keychain, never in a file), automatic restart after a crash, and an optional daily restart time.
- **Maps:** build the map rotation by adding maps from the installed list and moving them up or down;
  add a custom `.bsp` map with a file dialog.
- **Message of the day:** a formatting toolbar (bold, headings, colour, links, images, lists), a live
  preview and a starter template. Images and links need a web address every player can reach.
- **Add-ons:** Metamod:Source and RCBot2 (bots, bot count, hard mode, waypoint folder), with a check
  that they are really loaded. SourceMod is optional and explained below.
- **Backups:** back up settings and config files, and restore them. One is also made before each
  daily restart and each update. Passwords are never stored in backups.
- **Server updates:** check for a newer DoD:S build and update (the server is stopped, backed up,
  updated and started again). The dashboard shows when an update is available.
- **Network and firewall:** adapter choice, warnings if the server could be reachable from outside,
  and an optional Windows Firewall rule (see below).

**Bots tab.** Change how many bots there are (live, on a running server), turn hard mode on or off, see
who is on the server and kick a bot, tune behaviour (force a class, melee only, speed, how fast bots
join and more), and edit the bot roster: names, side, class and skill. Needs the bots add-on.

**Console.** Live server log (filter, problems only, pause, errors in red) plus a command box with
history (Up/Down arrows) and quick-command buttons, over RCON.

**Command cheat sheet** (top bar): 66 console commands, checked against a real server, with a
search box, a Copy button and "Use in console".

**Closing the window** hides the app in the system tray and your servers keep running. Open it again
from the tray icon. **Quit** in the tray menu asks whether to stop running servers too.
If a server crashes while the app is running, it is restarted (it gives up after 3 crashes in
5 minutes so a broken server cannot loop forever).

## Windows Firewall (optional)

During testing, other PCs could join without any firewall changes. The **Allow my home network through
the firewall** button adds a rule for the game port that only allows your **local subnet**. It changes a
Windows security setting, so Windows asks for administrator permission and nothing happens until you
approve. The rule is removed when you delete the profile (Windows asks again).

## SourceMod (optional extra)

SourceMod adds things like map voting. It is **off by default and not needed** for servers or bots.
During our testing Windows Defender quarantined the SourceMod download as
`Trojan:Win32/Suschil!rfn` (VirusTotal showed 6 of 52 generic detections, which usually means a false
positive, but we could not prove it). The app shows this disclaimer, makes you tick a box before
installing, and **never adds antivirus exclusions**. If your antivirus removes the files, that is
your choice to make.

## Command line

Everything the window does is also available as commands (`uv run dodsm --help`):

```text
dodsm app                              open the desktop window
dodsm ui                               same web UI in your browser instead
dodsm profile create|list|show|set|copy|delete|apply <name>
dodsm start|stop|restart <name>        dodsm status        dodsm logs <name>
dodsm rcon <name> status               run a console command
dodsm addon list|install|remove|bots|waypoints|verify <name> ...
dodsm maps list|add|remove <name> ...  dodsm backup create|list|restore <name>
dodsm update <name> [--apply]          dodsm firewall status|apply|remove <name>
dodsm shortcut [--start-menu]          create a Desktop or Start-menu shortcut
```

## Where things live

| What | Where |
| --- | --- |
| Server profiles (settings) | `%LOCALAPPDATA%\dodsm\profiles\<name>.json` |
| Backups | `%LOCALAPPDATA%\dodsm\backups\<name>\` |
| SteamCMD, add-on downloads, the saved 64-bit launcher | `%LOCALAPPDATA%\dodsm\` |
| RCON passwords | Windows Credential Manager (service `dodsm`) |
| Server files and logs | the folder you chose (log: `dod\console.log`) |

## Troubleshooting

- **"Port 27015 is already in use"** - another server or program has it. Pick a different game port on
  the Edit page, or close the other program.
- **Install fails with "Missing configuration" the first time** - the app retries once automatically;
  if the page still shows an error, press **Try again**.
- **"Steam could not be reached"** - check your connection, firewall and antivirus; SteamCMD must be allowed.
- **A server will not start** - open **Console** or run `uv run dodsm logs <name>`. A server that
  repeatedly crashes is left stopped with a note on its card.
- **Bots do not appear** - the server sleeps while empty; they join when the first player does.
  Use *Check that add-ons are loaded* on the Edit page.
- **Older Metamod builds only** - RCBot2 rejects Metamod newer than the pinned build, so add-on
  versions are pinned on purpose (with SHA-256 checks) and are not updated automatically.

## What version 1 does not do

Linux, public (internet) servers and port forwarding, game server tokens, FastDL (automatic custom-map
download for players), and a one-click installer. Servers run on the same PC as the app.

## Building the installer (for developers)

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

This makes `packaging\dist\dodsm\dodsm.exe` (the app, no Python needed) and, if Inno Setup 6 is
installed (`winget install JRSoftware.InnoSetup`), a per-user `setup.exe` in `packaging\dist-installer`.
Uninstalling removes only the program, never your servers, profiles or backups.

## Development

```powershell
uv sync
uv run ruff check
uv run pytest
```

Rules for contributors are in `CLAUDE.md`; the design history is in `handoff-server-manager.md`.
Dependency licenses are listed in `docs/licenses.md` (permissive licenses only; CI fails on GPL/AGPL).

## License

MIT. See `LICENSE`. Metamod:Source, RCBot2, SourceMod, SteamCMD and the DoD:S server are other
people's software, downloaded to your PC when you ask for them; they are not part of this repository.
