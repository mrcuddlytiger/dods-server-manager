# Dependency licenses

| Package | Use | License |
| --- | --- | --- |
| fastapi | web app | MIT |
| uvicorn | server | BSD-3-Clause |
| pydantic | models, validation | MIT |
| jinja2 | templates | BSD-3-Clause |
| htmx (vendored, v2) | UI interactions | 0BSD |
| sse-starlette | live console/logs | BSD-3-Clause |
| typer | CLI | MIT |
| httpx | downloads | BSD-3-Clause |
| psutil | process control | BSD-3-Clause |
| keyring | RCON passwords in the OS keychain | MIT |
| platformdirs | config/data paths | MIT |
| python-a2s | server query | MIT |

Dev only: pytest (MIT), ruff (MIT), pip-licenses (MIT).
Do not use the `rcon` PyPI package (GPLv3); we write our own RCON client.

Desktop shell (B2c): pywebview (BSD-3-Clause) and its dependencies bottle (MIT), proxy_tools (MIT),
pythonnet (MIT), clr_loader (MIT, checked from its LICENSE file), cffi (MIT-0), pycparser (BSD-3-Clause);
infi.systray (BSD) and setuptools (MIT). pystray was rejected: LGPL-3.

## Software this app downloads (not part of this repository, not redistributed)

The app downloads these to the user's own PC on request, with SHA-256 checks. Their licenses apply
to the user's copy; nothing here is bundled in this repository or in any installer.

| Software | Source | License |
| --- | --- | --- |
| SteamCMD | Valve (steamcdn-a.akamaihd.net) | Steam Subscriber Agreement |
| DoD:S dedicated server (app 232290) | Valve, via SteamCMD | Steam Subscriber Agreement |
| srcds_win64.exe (from the TF2 dedicated server, app 232250) | Valve, via SteamCMD | Steam Subscriber Agreement; copied out on the user's PC, never redistributed |
| Metamod:Source 2.0.0-git1411 | AlliedModders | zlib/libpng-style |
| RCBot2 v2.0-alpha9 | APGRoboCop (GitHub) | GPL (its zip includes GPL.txt); downloaded as a separate program, not linked into this app |
| SourceMod 1.12.0-git7264 (optional) | AlliedModders | GPLv3; optional, downloaded only after the user accepts a disclaimer |

## Notes

- `clr_loader` reports "UNKNOWN" in pip-licenses but ships an MIT LICENSE file (checked).
- Tray icon: `infi.systray` (BSD). `pystray` was rejected because it is LGPL-3.
- PyInstaller (build-time only, dev dependency) is GPLv2 with an exception that allows distributing
  built apps under any license; `pyinstaller-hooks-contrib` is Apache-2.0 / GPLv2 and is only used at
  build time. Neither is shipped in the packaged app as a library. `altgraph`, `pefile`,
  `pywin32-ctypes` (build helpers) are MIT/BSD.
- Inno Setup (builds the installer, not a Python dependency) is free for commercial use under its own license.
