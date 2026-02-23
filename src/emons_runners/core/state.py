"""Per-ticket JSON state, queue, and seen-tickets tracking.

All writes are atomic (write to tmp + rename) to prevent corruption.
"""

from __future__ import annotations

import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from emons_runners.core.log import log_debug, log_warn
from emons_runners.core.types import QueueStatus, WorkStage


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _atomic_write(path: Path, data: Any) -> None:
    """Write JSON atomically: write to tempfile then rename."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_fd, tmp_path = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with open(tmp_fd, "w") as f:
            json.dump(data, f, indent=2)
        Path(tmp_path).replace(path)
    except BaseException:
        Path(tmp_path).unlink(missing_ok=True)
        raise


# ---------------------------------------------------------------------------
# TicketState
# ---------------------------------------------------------------------------

class TicketState(BaseModel):
    jira_id: str
    branch: str
    worktree_path: str
    stage: WorkStage = WorkStage.INITIALIZED
    started_at: str = ""
    updated_at: str = ""
    retries: int = 0
    pr_url: str | None = None
    error: str | None = None


# ---------------------------------------------------------------------------
# QueueItem
# ---------------------------------------------------------------------------

class QueueItem(BaseModel):
    jira_id: str
    summary: str = ""
    added_at: str = ""
    status: QueueStatus = QueueStatus.PENDING


# ---------------------------------------------------------------------------
# StateManager
# ---------------------------------------------------------------------------

class StateManager:
    """Manages per-ticket state files and the work queue."""

    def __init__(self, state_dir: Path, queue_file: Path, seen_file: Path) -> None:
        self.state_dir = state_dir
        self.queue_file = queue_file
        self.seen_file = seen_file

    # -- ticket state -------------------------------------------------------

    def _state_path(self, jira_id: str) -> Path:
        return self.state_dir / f"{jira_id}.json"

    def exists(self, jira_id: str) -> bool:
        return self._state_path(jira_id).is_file()

    def create(self, jira_id: str, branch: str, worktree_path: str) -> TicketState:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        now = _now_iso()
        state = TicketState(
            jira_id=jira_id,
            branch=branch,
            worktree_path=worktree_path,
            stage=WorkStage.INITIALIZED,
            started_at=now,
            updated_at=now,
        )
        _atomic_write(self._state_path(jira_id), state.model_dump())
        log_debug(f"State created for {jira_id}")
        return state

    def get(self, jira_id: str) -> TicketState | None:
        path = self._state_path(jira_id)
        if not path.is_file():
            return None
        data = json.loads(path.read_text())
        return TicketState(**data)

    def get_stage(self, jira_id: str) -> WorkStage | None:
        state = self.get(jira_id)
        return state.stage if state else None

    def update(self, jira_id: str, **fields: Any) -> None:
        state = self.get(jira_id)
        if state is None:
            log_warn(f"No state file for {jira_id}")
            return
        data = state.model_dump()
        data.update(fields)
        data["updated_at"] = _now_iso()
        _atomic_write(self._state_path(jira_id), data)

    def update_stage(self, jira_id: str, stage: WorkStage) -> None:
        self.update(jira_id, stage=stage.value)
        log_debug(f"State {jira_id} -> {stage.value}")

    def increment_retries(self, jira_id: str) -> None:
        state = self.get(jira_id)
        if state:
            self.update(jira_id, retries=state.retries + 1)

    def remove(self, jira_id: str) -> None:
        path = self._state_path(jira_id)
        path.unlink(missing_ok=True)
        log_debug(f"State removed for {jira_id}")

    def list_all(self) -> list[TicketState]:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        result: list[TicketState] = []
        for f in sorted(self.state_dir.glob("*.json")):
            if f.name == "seen-tickets.json":
                continue
            try:
                data = json.loads(f.read_text())
                result.append(TicketState(**data))
            except (json.JSONDecodeError, ValueError):
                continue
        return result

    # -- queue operations ---------------------------------------------------

    def _read_queue(self) -> list[dict]:
        if not self.queue_file.is_file():
            return []
        try:
            return json.loads(self.queue_file.read_text())
        except json.JSONDecodeError:
            return []

    def queue_add(self, jira_id: str, summary: str = "") -> None:
        items = self._read_queue()
        items.append({
            "jira_id": jira_id,
            "summary": summary,
            "added_at": _now_iso(),
            "status": QueueStatus.PENDING.value,
        })
        _atomic_write(self.queue_file, items)
        log_debug(f"Queued: {jira_id}")

    def queue_next(self) -> str | None:
        items = self._read_queue()
        for item in items:
            if item.get("status") == QueueStatus.PENDING.value:
                return item["jira_id"]
        return None

    def queue_mark(self, jira_id: str, status: QueueStatus) -> None:
        items = self._read_queue()
        for item in items:
            if item["jira_id"] == jira_id:
                item["status"] = status.value
        _atomic_write(self.queue_file, items)

    def queue_list(self) -> list[QueueItem]:
        return [QueueItem(**item) for item in self._read_queue()]

    def queue_pending_count(self) -> int:
        return sum(1 for i in self._read_queue() if i.get("status") == QueueStatus.PENDING.value)

    def queue_processing_count(self) -> int:
        return sum(1 for i in self._read_queue() if i.get("status") == QueueStatus.PROCESSING.value)

    # -- seen tickets -------------------------------------------------------

    def _read_seen(self) -> dict[str, str]:
        if not self.seen_file.is_file():
            return {}
        try:
            return json.loads(self.seen_file.read_text())
        except json.JSONDecodeError:
            return {}

    def seen_mark(self, jira_id: str) -> None:
        seen = self._read_seen()
        seen[jira_id] = _now_iso()
        _atomic_write(self.seen_file, seen)

    def seen_is_new(self, jira_id: str) -> bool:
        return jira_id not in self._read_seen()
