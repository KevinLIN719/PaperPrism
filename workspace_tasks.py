"""Bounded, workspace-fair execution of local background tasks."""
from collections import Counter, deque
from contextvars import copy_context
from dataclasses import dataclass, field
import json
import threading
import time
import uuid

from workspace_store import WORKSPACES, WorkspaceContext, atomic_json


class QueueFull(RuntimeError):
    pass


class Cancelled(RuntimeError):
    pass


@dataclass
class Task:
    workspace: str
    kind: str
    doc_id: str | None = None
    doc_generation: int | None = None
    task_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    status: str = "queued"
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    error: str | None = None
    result: object = None
    deltas: list = field(default_factory=list)
    cancelled: threading.Event = field(default_factory=threading.Event)
    lock: threading.RLock = field(default_factory=threading.RLock)
    committed: bool = False

    def check(self):
        if self.cancelled.is_set():
            raise Cancelled("任务已取消")

    def emit(self, delta):
        with self.lock:
            self.check()
            if len(self.deltas) >= 16384:
                raise ValueError("任务输出过长")
            self.deltas.append(delta)

    def commit(self, operation):
        with self.lock:
            self.check()
            result = operation()
            self.committed = True
            return result

    def summary(self):
        return {k: getattr(self, k) for k in ("task_id", "workspace", "kind", "doc_id",
                 "status", "created_at", "updated_at")} | {
                     "progress": 1 if self.status == "completed" else 0,
                     "error": "任务失败" if self.status == "failed" else None}


class TaskPool:
    def __init__(self, workspace_root, *, queued=8, running=1, capacity=2):
        self.root = workspace_root
        self.queue_limit = queued
        self.running_limit = running
        self.capacity = capacity
        self.lock = threading.RLock()
        self.tasks = {}
        self.queues = {ws: deque() for ws in WORKSPACES}
        self.round_robin = deque(WORKSPACES)
        self.running = Counter()
        for ws in WORKSPACES:
            directory = WorkspaceContext.isolated(self.root / ws / "tasks")
            for path in directory.glob("*.json"):
                row = json.loads(WorkspaceContext.isolated(path).read_text(encoding="utf-8"))
                task = Task(**row)
                if task.status in ("queued", "running"):
                    task.status = "interrupted"
                    self._persist(task)
                self.tasks[task.task_id] = task

    def _persist(self, task):
        row = task.summary()
        row.pop("progress")
        row["result"] = task.result
        row["error"] = task.error
        path = WorkspaceContext.isolated(self.root / task.workspace / "tasks" / (task.task_id + ".json"))
        atomic_json(path, row)

    def submit(self, workspace, kind, operation, *, doc_id=None, doc_generation=None):
        task = Task(workspace, kind, doc_id, doc_generation)
        with self.lock:
            queue = self.queues[workspace]
            if len(queue) >= self.queue_limit:
                raise QueueFull("工作区任务队列已满")
            self._persist(task)
            self.tasks[task.task_id] = task
            queue.append((task, copy_context(), operation))
            self._dispatch()
        return task

    def _dispatch(self):
        while sum(self.running.values()) < self.capacity:
            for _ in WORKSPACES:
                ws = self.round_robin[0]
                self.round_robin.rotate(-1)
                if self.queues[ws] and self.running[ws] < self.running_limit:
                    break
            else:
                return
            task, context, operation = self.queues[ws].popleft()
            self.running[ws] += 1
            task.status = "running"
            threading.Thread(target=self._execute, args=(task, context, operation), daemon=True).start()

    def _execute(self, task, context, operation):
        try:
            task.check()
            result = context.run(operation, task)
            with task.lock:
                task.check()
                task.result = result
                task.status = "completed"
        except Exception as error:
            with task.lock:
                task.status = "cancelled" if task.cancelled.is_set() else "failed"
                task.error = None if task.status == "cancelled" else str(error)
        finally:
            with self.lock:
                task.updated_at = time.time()
                try:
                    self._persist(task)
                finally:
                    self.running[task.workspace] -= 1
                    self._dispatch()

    def cancel(self, task_id, workspace=None):
        with self.lock:
            task = self.get(task_id, workspace)
            with task.lock:
                if task.status in ("queued", "running") and not task.committed:
                    task.cancelled.set()
                    if task.status == "queued":
                        queue = self.queues[task.workspace]
                        self.queues[task.workspace] = deque(entry for entry in queue if entry[0] is not task)
                        task.status = "cancelled"
                        task.updated_at = time.time()
                        self._persist(task)
                return task.summary()

    def get(self, task_id, workspace=None):
        with self.lock:
            task = self.tasks.get(task_id)
            if task is None or (workspace is not None and task.workspace != workspace):
                raise KeyError("任务不存在")
            return task

    def detail(self, task_id, cursor, workspace=None):
        task = self.get(task_id, workspace)
        with task.lock:
            offset = min(cursor, len(task.deltas))
            return {**task.summary(), "result": task.result, "error": task.error,
                    "cursor": len(task.deltas), "deltas": task.deltas[offset:]}

    def summaries(self, workspace=None):
        with self.lock:
            return [task.summary() for task in reversed(self.tasks.values())
                    if workspace is None or task.workspace == workspace]
