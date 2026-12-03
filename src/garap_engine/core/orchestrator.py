"""1. Orchestrator: task queue, scheduler, state machine, retry."""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable


class TaskStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    BLOCKED = "blocked"
    CANCELLED = "cancelled"


ALLOWED_TRANSITIONS: dict[TaskStatus, set[TaskStatus]] = {
    TaskStatus.QUEUED: {TaskStatus.RUNNING, TaskStatus.CANCELLED, TaskStatus.BLOCKED},
    TaskStatus.RUNNING: {
        TaskStatus.SUCCEEDED, TaskStatus.FAILED, TaskStatus.WAITING_APPROVAL,
        TaskStatus.BLOCKED, TaskStatus.QUEUED,  # QUEUED = retry requeue
    },
    TaskStatus.WAITING_APPROVAL: {TaskStatus.QUEUED, TaskStatus.CANCELLED, TaskStatus.BLOCKED},
    TaskStatus.BLOCKED: {TaskStatus.QUEUED, TaskStatus.CANCELLED},
    TaskStatus.FAILED: {TaskStatus.QUEUED},
    TaskStatus.SUCCEEDED: set(),
    TaskStatus.CANCELLED: set(),
}


class InvalidTransition(ValueError):
    pass


@dataclass
class Task:
    kind: str
    payload: dict[str, Any] = field(default_factory=dict)
    priority: int = 100  # lower runs first
    max_retries: int = 3
    run_at: float = 0.0  # epoch seconds; 0 = now
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:16])
    status: TaskStatus = TaskStatus.QUEUED
    attempts: int = 0
    last_error: str | None = None
    result: Any = None
    history: list[dict[str, Any]] = field(default_factory=list)

    def transition(self, to: TaskStatus, note: str = "") -> None:
        if to not in ALLOWED_TRANSITIONS[self.status]:
            raise InvalidTransition(f"{self.status.value} -> {to.value} is not allowed")
        self.history.append({"from": self.status.value, "to": to.value, "note": note, "ts": time.time()})
        self.status = to

    def backoff_seconds(self) -> float:
        return min(300.0, 2.0 ** max(0, self.attempts - 1) * 5.0)


Handler = Callable[[Task], Any]


class Orchestrator:
    """In-process queue. Persist tasks through core.db when durability matters."""

    def __init__(self, db: Any | None = None) -> None:
        self.db = db
        self.tasks: dict[str, Task] = {}
        self.handlers: dict[str, Handler] = {}

    def register(self, kind: str, handler: Handler) -> None:
        self.handlers[kind] = handler

    def enqueue(self, task: Task) -> Task:
        self.tasks[task.id] = task
        if self.db is not None:
            self.db.upsert_task(task)
        return task

    def due_tasks(self, now: float | None = None) -> list[Task]:
        now = time.time() if now is None else now
        due = [t for t in self.tasks.values() if t.status == TaskStatus.QUEUED and t.run_at <= now]
        return sorted(due, key=lambda t: (t.priority, t.run_at))

    def run_once(self, now: float | None = None) -> Task | None:
        due = self.due_tasks(now)
        if not due:
            return None
        task = due[0]
        handler = self.handlers.get(task.kind)
        task.transition(TaskStatus.RUNNING, "dispatch")
        task.attempts += 1
        if handler is None:
            task.last_error = f"no handler for kind={task.kind}"
            task.transition(TaskStatus.BLOCKED, task.last_error)
            self._persist(task)
            return task
        try:
            task.result = handler(task)
        except PermissionError as exc:  # approval / scope gates surface as blocked, not failed
            task.last_error = str(exc)
            task.transition(TaskStatus.BLOCKED, task.last_error)
        except Exception as exc:  # noqa: BLE001 - recorded, then retried or failed
            task.last_error = f"{type(exc).__name__}: {exc}"
            if task.attempts <= task.max_retries:
                task.run_at = time.time() + task.backoff_seconds()
                task.transition(TaskStatus.QUEUED, f"retry scheduled: {task.last_error}")
            else:
                task.transition(TaskStatus.FAILED, task.last_error)
        else:
            task.transition(TaskStatus.SUCCEEDED, "handler returned")
        self._persist(task)
        return task

    def _persist(self, task: Task) -> None:
        if self.db is not None:
            self.db.upsert_task(task)
