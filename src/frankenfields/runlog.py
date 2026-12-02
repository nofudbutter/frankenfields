"""Structured run log: the agent's step-by-step trail shown in the app and MCP tools."""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

STATUSES = ("info", "ok", "warn", "error")
_ROOT = str(Path(__file__).resolve().parents[2])


@dataclass
class Event:
    t: str
    step: str
    status: str
    message: str
    details: dict[str, Any] = field(default_factory=dict)


class RunLog:
    def __init__(self, on_event: Callable[[Event], None] | None = None):
        self.events: list[Event] = []
        self.on_event = on_event
        self._t0 = time.time()
        self._step_t: dict[str, float] = {}

    def event(self, step: str, status: str, message: str, **details: Any) -> Event:
        if status not in STATUSES:
            raise ValueError(f"unknown status {status!r}")
        ev = Event(datetime.now(timezone.utc).isoformat(timespec="seconds"), step, status, _jsonable(message), _jsonable(details))
        self.events.append(ev)
        if self.on_event:
            self.on_event(ev)
        return ev

    def info(self, step: str, message: str, **d: Any) -> Event:
        return self.event(step, "info", message, **d)

    def ok(self, step: str, message: str, **d: Any) -> Event:
        return self.event(step, "ok", message, **d)

    def warn(self, step: str, message: str, **d: Any) -> Event:
        return self.event(step, "warn", message, **d)

    def error(self, step: str, message: str, **d: Any) -> Event:
        return self.event(step, "error", message, **d)

    def start(self, step: str) -> None:
        self._step_t[step] = time.time()

    def elapsed(self, step: str) -> float:
        return round(time.time() - self._step_t.get(step, self._t0), 1)

    @property
    def has_errors(self) -> bool:
        return any(e.status == "error" for e in self.events)

    def to_list(self) -> list[dict]:
        return [asdict(e) for e in self.events]

    def save(self, path: Path) -> None:
        path.write_text(json.dumps(self.to_list(), indent=1))

    @staticmethod
    def load(path: Path) -> list[dict]:
        return json.loads(path.read_text())


def _jsonable(obj: Any) -> Any:
    """Convert numpy scalars, paths and other objects so the log is JSON serializable."""
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, str):
        return obj.replace(_ROOT + "/", "")
    if isinstance(obj, (int, float, bool)) or obj is None:
        return obj
    if hasattr(obj, "item"):
        try:
            return obj.item()
        except Exception:  # noqa: BLE001
            pass
    return str(obj)
