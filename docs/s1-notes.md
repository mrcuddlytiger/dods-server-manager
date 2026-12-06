# S1 hand-test notes (6 Dec 2026)

Result: **passed.** A 64-bit DoD:S server on `sv_lan 1` with Metamod:Source 2 and RCBot2 ran on
Andrew's PC. It appeared in the LAN server list on a second PC, which joined and played against bots
(captured flags, was killed). Test folder: `C:\TestServers\s1`.

## Install

| Step | Detail |
| --- | --- |
| SteamCMD | `https://steamcdn-a.akamaihd.net/client/installer/steamcmd.zip`; run once to self-update |
| Server | `app_update 232290 validate`, anonymous login, 1.9 GB. **First attempt often fails** with `Missing configuration`; the second succeeds (B1 retries once) |
| Default launcher | `srcds.exe` is **32-bit** (WOW64). It has no 64-bit switch |
| 64-bit launcher | `srcds_win64.exe` is NOT in app 232290. Copy it from the TF2 dedicated server (app 232250; Valve issue #7057). Anonymous `download_depot` for TF2's Windows depot 232255 fails (`No subscription`), so the full 14 GB TF2 server install is the only route found so far |
| Steam API | `bin\x64\steam_api64.dll` already present in the DoD:S install |
| Token | `+sv_lan 1` starts and is joinable without a game server token |

Launch (from the server folder):
`srcds_win64.exe -console -game dod +sv_lan 1 +maxplayers 24 +map dod_flash +map dod_avalanche`

## Add-on versions that work (64-bit)

| Add-on | Version | SHA-256 |
| --- | --- | --- |
| Metamod:Source | 2.0.0-git1411 (`https://mms.alliedmods.net/mmsdrop/2.0/mmsource-2.0.0-git1411-windows.zip`) | `d29a4aa23144b2a073a09f05efd1b6b1613f4a284ef76f7be7e28feae0f1c07e` |
| RCBot2 | v2.0-alpha9 (`https://github.com/APGRoboCop/rcbot2/releases/download/v2.0-alpha9/rcbot2alpha9.zip`) | `24c380fe864a5e8a1d15d76ed0440d1eb457e59ebf1a73dcd21037c4250dc0d3` |
| srcds_win64.exe (from TF2 server) | 220312 bytes | `339a61a86121165e05429f7361de44e6549ef2aceed6d3549a6186606d6aa97e` |

Extract both zips into `<server>\dod\`. RCBot2 alpha9's zip includes the DoD:S waypoints
(`addons/rcbot2/waypoints/dod/`).

## Findings

- **Metamod build matters.** RCBot2 alpha8 and alpha9 load on Metamod 2.0 builds up to git1411.
  Builds git1460 and newer (up to git1494, the latest) are rejected: `Older Metamod version
  required, probably 1.0 (14 < 18)`. No builds are published between git1411 and git1460.
  Metamod 1.12 or older does not work at all (RCBot2 release notes). Newer Metamod builds must be
  retested before the catalog is bumped.
- **First map does not load Metamod.** The log says `You must change the map to activate
  Metamod:Source`. Launch with two `+map` arguments, or change map once after start.
  Commands in `autoexec.cfg` run too early and report `Unknown command "rcbotd"`; put
  `rcbotd addbot` lines in `cfg/server.cfg`, which runs on every map load (so bots are added
  again each map; B6 should handle bot count more carefully, e.g. `rcbot_quota`/config.ini).
- The 32-bit `metamod.vdf` logs `Unable to load plugin "addons/metamod/bin/server"` in a 64-bit
  server. Harmless.
- RCBot2 `.rcv/.rcd/.rcb` learning-data errors on first play are expected; the files get created.
- Even with `sv_lan 1` the server keeps an outbound HTTPS connection to Valve (Steam).
- Check loaded with `meta list` (shows `RCBot2 (2.0-alpha9 x86-64 ...)`); `rcbotd` is only known
  after Metamod is active.
- No Windows Firewall prompt appeared; the join worked anyway. B7 still adds an explicit rule.

## Not tested / on hold

- **SourceMod:** left out. Defender quarantined `sourcemod-1.12.0-git7264-windows.zip`
  (SHA-256 `ee7def63ee19d56ad612fd7fd74acaa3434e89088ad55a651d795b0764de455a`) as
  `Trojan:Win32/Suschil!rfn`; VirusTotal showed 6/52 generic detections. Unresolved.
- The 32-bit fallback was not needed.
- RCBot2 open issue #60 ("[DODS] Bots spawn with no objectives") was not seen in play, but only a
  short session on `dod_avalanche` was tested.

## For the app (B1, B6, B7)

- B1: also obtain `srcds_win64.exe`. **Decided (6 Dec 2026): do not redistribute it.** Valve's
  Steam Subscriber Agreement licenses, not sells, its software and grants no redistribution
  right that I found, and this repo is public. Instead the app downloads the TF2 dedicated server
  (app 232250) into a temporary folder on the user's PC, copies out `srcds_win64.exe`, deletes the
  rest, and caches the file in the app data folder. The wizard must warn first: about 10.5 GB to
  download and 14 GB of disk, to fetch one launcher file. Reuse an existing TF2 server install if
  found. Keep the app-info retry.
- B6: pin Metamod git1411 + RCBot2 alpha9 with the hashes above; verify with `meta list`.
- Launch line: two `+map` arguments; bots via `server.cfg`.
