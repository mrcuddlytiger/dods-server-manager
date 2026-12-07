"""Start, stop and supervise srcds processes.

State lives in small JSON files (one per profile), so any dodsm process (the app or the CLI)
can discover servers that are already running. Servers are separate OS processes: they do not
die when the app window closes.
"""

import json
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import platformdirs
import psutil

from dodsm.services.backup import create_backup
from dodsm.services.config import launch_command, write_config
from dodsm.services.profiles import Profile, ProfileError, ProfileStore, get_rcon_password
from dodsm.services.query import query_server
from dodsm.services.rcon import rcon_quit
from dodsm.services.updates import latest_build
from dodsm.services.winproc import hide_windows_of

LOG_KEEP = 5  # server.log plus 4 older ones


class ProcessError(Exception):
    """User-facing process problem."""


@dataclass(frozen=True)
class Status:
    name: str
    running: bool
    pid: int | None = None
    started_at: float | None = None
    desired: bool = False
    note: str = ""


def default_data_dir() -> Path:
    return Path(platformdirs.user_data_dir("dodsm", appauthor=False))


def port_conflicts(port: int, bind_ip: str | None) -> list[str]:
    """Names of the protocols (UDP/TCP) that cannot bind this port on this machine right now."""
    busy = []
    for proto, kind in (("UDP", socket.SOCK_DGRAM), ("TCP", socket.SOCK_STREAM)):
        with socket.socket(socket.AF_INET, kind) as s:
            try:
                s.bind((bind_ip or "0.0.0.0", port))
            except OSError:
                busy.append(proto)
    return busy


def rotate_log(path: Path, keep: int = LOG_KEEP) -> None:
    """server.log -> server.log.1 -> ... dropping the oldest."""
    if not path.exists():
        return
    oldest = path.with_name(f"{path.name}.{keep - 1}")
    oldest.unlink(missing_ok=True)
    for i in range(keep - 2, 0, -1):
        src = path.with_name(f"{path.name}.{i}")
        if src.exists():
            src.replace(path.with_name(f"{path.name}.{i + 1}"))
    path.replace(path.with_name(f"{path.name}.1"))


class ProcessManager:
    def __init__(
        self,
        data_dir: Path | None = None,
        command_for: Callable[[Profile], list[str]] = launch_command,
        graceful_quit: Callable[[Profile], bool] | None = rcon_quit,
    ) -> None:
        """graceful_quit: tries to stop the server politely (B4 plugs in RCON `quit`)."""
        self.data_dir = data_dir or default_data_dir()
        self.command_for = command_for
        self.graceful_quit = graceful_quit
        self._children: dict[str, subprocess.Popen] = {}  # reaped by psutil/OS on exit

    # --- state files -------------------------------------------------------------------
    def _state_path(self, name: str) -> Path:
        return self.data_dir / "run" / f"{name}.json"

    def _read(self, name: str) -> dict:
        try:
            return json.loads(self._state_path(name).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _write(self, name: str, state: dict) -> None:
        path = self._state_path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state), encoding="utf-8")

    def _process(self, name: str) -> psutil.Process | None:
        """The live process for this profile, or None. Guards against reused PIDs."""
        state = self._read(name)
        pid, created = state.get("pid"), state.get("create_time")
        if not pid:
            return None
        try:
            proc = psutil.Process(pid)
            if abs(proc.create_time() - created) > 1.0:
                return None
            if proc.status() == psutil.STATUS_ZOMBIE:
                return None
            return proc if proc.is_running() else None
        except psutil.Error:
            return None

    # --- public API --------------------------------------------------------------------
    def status(self, name: str) -> Status:
        state = self._read(name)
        proc = self._process(name)
        return Status(
            name=name,
            running=proc is not None,
            pid=proc.pid if proc else None,
            started_at=state.get("started_at") if proc else None,
            desired=bool(state.get("desired")),
            note=state.get("note", ""),
        )

    def start(self, profile: Profile, others: list[Profile] | None = None) -> Status:
        name = profile.name
        if self._process(name):
            raise ProcessError(f"'{name}' is already running.")
        for other in others or []:
            if (
                other.name != name
                and other.game_port == profile.game_port
                and self._process(other.name)
            ):
                raise ProcessError(
                    f"Port {profile.game_port} is used by the running server '{other.name}'."
                )
        busy = port_conflicts(profile.game_port, profile.bind_ip)
        if busy:
            raise ProcessError(
                f"Port {profile.game_port} is already in use ({'/'.join(busy)}) by another "
                "program. Pick another game port or close that program."
            )
        try:
            write_config(profile, get_rcon_password(profile))
            cmd = self.command_for(profile)
        except (OSError, FileNotFoundError) as e:
            raise ProcessError(str(e)) from e
        if "-condebug" not in cmd and Path(cmd[0]).name.lower().startswith("srcds"):
            cmd.append("-condebug")  # srcds also writes dod/console.log

        # srcds writes its own log (-condebug). Keep the last few runs next to it.
        log = profile.install_dir / "dod" / "console.log"
        rotate_log(log)
        # srcds -console needs a real console to read from. Redirect nothing: give it its own
        # hidden console (redirecting stdin/stdout makes it die with GetNumberOfConsoleInputEvents).
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
        try:
            popen = subprocess.Popen(  # argument list, never a shell string
                cmd, cwd=profile.install_dir, creationflags=flags
            )
        except OSError as e:
            raise ProcessError(f"Could not start the server: {e}") from e
        proc = psutil.Process(popen.pid)
        self._write(
            name,
            {
                "pid": proc.pid,
                "create_time": proc.create_time(),
                "started_at": time.time(),
                "desired": True,
                "log": str(log),
            },
        )
        self._children[name] = popen
        if Path(cmd[0]).name.lower().startswith("srcds"):
            # srcds draws its own console window; the app's Console tab replaces it
            threading.Thread(
                target=hide_windows_of, args=(popen.pid,), name=f"dodsm-hide-{name}", daemon=True
            ).start()
        return self.status(name)

    def stop(self, profile: Profile, graceful_wait: float = 10.0, kill_wait: float = 5.0) -> Status:
        """Stop politely if possible, then terminate, then kill. Clears 'desired'."""
        name = profile.name
        state = self._read(name)
        self._write(name, {**state, "desired": False, "note": ""})
        proc = self._process(name)
        if proc is None:
            return self.status(name)
        if self.graceful_quit is not None:
            try:
                if self.graceful_quit(profile):
                    self._wait(proc, graceful_wait)
            except Exception:  # the polite way failing must never block stopping
                pass
        if proc.is_running():
            self._terminate(proc, kill_wait)
        return self.status(name)

    def restart(self, profile: Profile, others: list[Profile] | None = None) -> Status:
        self.stop(profile)
        return self.start(profile, others)

    def tail_log(self, name: str, lines: int = 50) -> list[str]:
        log = self._read(name).get("log")
        path = Path(log) if log else None
        if path is None or not path.exists():
            return []
        return path.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:]

    # --- internals ---------------------------------------------------------------------
    @staticmethod
    def _wait(proc: psutil.Process, timeout: float) -> bool:
        try:
            proc.wait(timeout)
            return True
        except psutil.TimeoutExpired:
            return False
        except psutil.Error:
            return True

    def _terminate(self, proc: psutil.Process, kill_wait: float) -> None:
        try:
            family = [*proc.children(recursive=True), proc]
            for p in family:
                p.terminate()
            _, alive = psutil.wait_procs(family, timeout=kill_wait)
            for p in alive:
                p.kill()
            psutil.wait_procs(alive, timeout=kill_wait)
        except psutil.NoSuchProcess:
            pass


class Supervisor:
    """Restarts servers that should be running but are not. Call tick() on a timer."""

    def __init__(
        self,
        manager: ProcessManager,
        store: ProfileStore,
        max_restarts: int = 3,
        window: float = 300.0,
        clock: Callable[[], float] = time.time,
        check_updates: bool = False,
        query: Callable = query_server,
    ) -> None:
        self.manager, self.store = manager, store
        self.check_updates, self.query = check_updates, query
        self.latest_build: str | None = None
        self._last_update_check = 0.0
        self._update_thread: threading.Thread | None = None
        self.max_restarts, self.window, self.clock = max_restarts, window, clock
        self._restarts: dict[str, list[float]] = {}
        self.events: list[str] = []

    def _note(self, msg: str) -> None:
        self.events.append(f"{time.strftime('%H:%M:%S')} {msg}")
        del self.events[:-100]

    def tick(self) -> None:
        profiles: list[Profile] = []
        for name in self.store.list():
            try:
                profiles.append(self.store.load(name))
            except ProfileError:
                continue
        self._maybe_check_updates(self.clock())
        for p in profiles:
            st = self.manager.status(p.name)
            now = self.clock()
            if st.running:
                self._scheduled_restart(p, st, profiles, now)
                continue
            if not st.desired or not p.restart.auto_on_crash:
                continue
            recent = [t for t in self._restarts.get(p.name, []) if now - t < self.window]
            if len(recent) >= self.max_restarts:
                self._give_up(p, f"crashed {len(recent)} times in {self.window / 60:.0f} minutes")
                continue
            self._note(f"'{p.name}' is not running; restarting")
            try:
                p = self.store.ensure_rcon(p)
                self.manager.start(p, profiles)
                self._restarts[p.name] = [*recent, now]
            except ProcessError as e:
                self._restarts[p.name] = [*recent, now]
                self._note(f"restart of '{p.name}' failed: {e}")

    def _scheduled_restart(self, p: Profile, st, profiles: list[Profile], now: float) -> None:
        """Restart once a day at restart.daily_at, after a backup, waiting for humans to leave."""
        if not p.restart.daily_at or st.started_at is None:
            return
        hour, minute = (int(x) for x in p.restart.daily_at.split(":"))
        due = (
            datetime.fromtimestamp(now)
            .replace(hour=hour, minute=minute, second=0, microsecond=0)
            .timestamp()
        )
        if now < due or st.started_at >= due:
            return  # not time yet, or it already restarted since the scheduled time
        if now < due + 3600:  # give players up to an hour to finish
            info = self.query(p)
            if info is not None and info.players - info.bots > 0:
                return
        try:
            create_backup(p, self.manager.data_dir)
            self._note(f"daily restart of '{p.name}'")
            self.manager.restart(self.store.ensure_rcon(p), profiles)
        except Exception as e:  # keep supervising the other servers
            self._note(f"daily restart of '{p.name}' failed: {e}")

    def _maybe_check_updates(self, now: float) -> None:
        if not self.check_updates or now - self._last_update_check < 86400:
            return
        if self._update_thread is not None and self._update_thread.is_alive():
            return
        self._last_update_check = now

        def work() -> None:
            try:
                self.latest_build = latest_build()
            except Exception as e:  # offline, no SteamCMD yet...
                self._note(f"update check failed: {e}")

        self._update_thread = threading.Thread(target=work, name="dodsm-updates", daemon=True)
        self._update_thread.start()

    def _give_up(self, p: Profile, why: str) -> None:
        state = self.manager._read(p.name)
        self.manager._write(
            p.name, {**state, "desired": False, "note": f"Stopped restarting: {why}."}
        )
        self._note(f"giving up on '{p.name}': {why}")

    def stop_all(self) -> None:
        for name in self.store.list():
            if self.manager.status(name).running:
                self.manager.stop(self.store.load(name))


def python_fake_command(_: Profile) -> list[str]:
    """For tests: a stand-in server that just sleeps."""
    return [sys.executable, "-c", "import time; time.sleep(120)"]


class SupervisorThread:
    """Runs Supervisor.tick() every few seconds in the background."""

    def __init__(self, supervisor: Supervisor, interval: float = 3.0) -> None:
        import threading

        self.supervisor, self.interval = supervisor, interval
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="dodsm-supervisor", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            try:
                self.supervisor.tick()
            except Exception as e:  # supervision must never die
                self.supervisor._note(f"supervisor error: {e}")
