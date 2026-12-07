"""Run long tasks (installs) in a background thread and keep their progress lines."""

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

MAX_LINES = 500


@dataclass
class Job:
    name: str
    state: str = "running"  # running | done | failed
    lines: list[str] = field(default_factory=list)
    error: str = ""
    started: float = field(default_factory=time.time)


class JobRunner:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    def get(self, name: str) -> Job | None:
        return self._jobs.get(name)

    def start(self, name: str, work: Callable[[Callable[[str], None]], None]) -> Job:
        """Run work(progress) in a thread. Refuses a second job under the same name."""
        with self._lock:
            existing = self._jobs.get(name)
            if existing and existing.state == "running":
                return existing
            job = Job(name)
            self._jobs[name] = job

        def progress(line: str) -> None:
            job.lines.append(line)
            del job.lines[:-MAX_LINES]

        def run() -> None:
            try:
                work(progress)
                job.state = "done"
            except Exception as e:  # shown to the user; never crash the thread silently
                job.error = str(e) or type(e).__name__
                job.state = "failed"

        threading.Thread(target=run, name=f"dodsm-job-{name}", daemon=True).start()
        return job
