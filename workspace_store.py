"""Workspace document publication and historical library access."""
import json
import os
import re
import shutil
import tempfile
import threading
import time
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path

import store

WORKSPACES = ("literature", "books", "code")
ROOT = Path(__file__).resolve().parent
LOCK = threading.RLock()
ACTIVE = ContextVar("studyone_workspace", default=None)
TASK = ContextVar("studyone_document_task", default=None)
DOCUMENTS = ContextVar("studyone_document_generations", default=None)
SHA = re.compile(r"[0-9a-f]{64}")


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(value, handle, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


@dataclass(frozen=True)
class WorkspaceContext:
    workspace: str
    root: Path

    def __post_init__(self):
        if self.workspace not in WORKSPACES:
            raise ValueError("无效工作区")

    @staticmethod
    def isolated(path):
        if path.resolve() != path:
            raise ValueError("工作区目录不允许链接到其他位置")
        return path

    @property
    def state(self):
        return self.isolated(self.root / "store" / "workspaces" / self.workspace)

    @property
    def files(self):
        return self.isolated(self.root / "data" / "workspaces" / self.workspace / "files")

    def manifest(self, doc_id):
        if not isinstance(doc_id, str) or not SHA.fullmatch(doc_id):
            raise ValueError("无效文档 ID")
        return self.isolated(self.state / "documents" / (doc_id + ".json"))

    def record(self, doc_id):
        return self.isolated(self.state / "records" / (doc_id + ".json"))

    def lookup(self, doc_id, *, deleted=False):
        try:
            item = json.loads(self.manifest(doc_id).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(item, dict) or "updated" not in item:
            return None
        return item if deleted or not item.get("deleted") else None

    def documents(self):
        return sorted(
            (entry for path in (self.state / "documents").glob("*.json")
             if SHA.fullmatch(path.stem) and (entry := self.lookup(path.stem))),
            key=lambda item: item["updated"], reverse=True,
        )

    def resolve(self, doc_id=None, path=None):
        if doc_id is None:
            if not isinstance(path, str):
                raise ValueError("缺少文档 ID 或路径")
            absolute = (self.root / path).resolve()
            if not absolute.is_relative_to(self.files.resolve()):
                raise ValueError("文档不属于当前工作区")
            doc_id = absolute.relative_to(self.files.resolve()).parts[0]
        item = self.lookup(doc_id)
        if not item:
            raise ValueError("文档不属于当前工作区")
        full = (self.root / item["path"]).resolve()
        if (not full.is_relative_to(self.files.resolve()) or not full.is_file()
                or (path is not None and (self.root / path).resolve() != full)):
            raise ValueError("文档路径无效")
        return item, full

    def publish(self, name, source, legacy_record=None, expected_sha=None):
        if self.workspace == "code":
            raise ValueError("代码区不接收 PDF")
        self.files.mkdir(parents=True, exist_ok=True)
        staged = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.files, delete=False) as handle:
                staged = Path(handle.name)
                shutil.copyfileobj(source, handle)
                handle.flush()
                os.fsync(handle.fileno())
            sha = store.sha_of(staged)
            if expected_sha is not None and expected_sha != sha:
                raise ValueError("旧文件已变更，请重新导入")
            with LOCK:
                previous = self.lookup(sha, deleted=True)
                if previous and not previous.get("deleted"):
                    return {**previous, "already_exists": True}
                generation = previous["generation"] + 1 if previous else 1
                name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .") or "upload.pdf"
                if len(name) > 150:
                    name = name[:146] + ".pdf"
                destination = self.files / sha / str(generation) / name
                self.isolated(destination).parent.mkdir(parents=True, exist_ok=True)
                kb = round(staged.stat().st_size / 1024)
                path = destination.relative_to(self.root).as_posix()
                item = dict(doc_id=sha, sha=sha, generation=generation, name=name,
                            path=path, kb=kb, updated=time.time())
                os.replace(staged, destination)
                record_path = self.record(sha)
                if legacy_record is not None and not record_path.exists():
                    atomic_json(record_path, {**legacy_record, "path": path,
                                              "file": name, "sha": sha})
                if record_path.exists():
                    record = json.loads(record_path.read_text(encoding="utf-8"))
                    atomic_json(record_path, {**record, "path": path, "file": name})
                atomic_json(self.manifest(sha), item)
                return {**item, "already_exists": False}
        finally:
            if staged is not None:
                staged.unlink(missing_ok=True)

    def delete(self, item, full, keep):
        with LOCK:
            current = self.lookup(item["doc_id"])
            if not current or current["generation"] != item["generation"]:
                raise ValueError("文档已变更")
            atomic_json(self.manifest(item["doc_id"]), {**item, "deleted": True})
            if not keep:
                self.record(item["doc_id"]).unlink(missing_ok=True)
            full.unlink(missing_ok=True)


def legacy_path(root, path):
    if not isinstance(path, str) or not path.startswith("papers/"):
        raise ValueError("无效旧库路径")
    full = (root / path).resolve()
    base = (root / "papers").resolve()
    if (not base.is_relative_to(root.resolve()) or not full.is_relative_to(base)
            or full.suffix.lower() != ".pdf" or not full.is_file()):
        raise ValueError("找不到旧库 PDF")
    return full


def legacy_item(root, path):
    full = legacy_path(root, path)
    sha = store.sha_of(full)
    try:
        record = json.loads((root / "store" / (sha[:12] + ".json")).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        record = None
    if not isinstance(record, dict) or record.get("sha") != sha:
        record = None
    data = record or {}
    item = dict(legacy_path=path, name=full.name, kb=round(full.stat().st_size / 1024),
                sha=sha, has_record=record is not None, pages=(data.get("parse") or {}).get("pages"),
                notes=len(data.get("notes") or []), asks=len(data.get("asks") or []),
                annots=len(data.get("annots") or []),
                suggested_workspace="books" if (data.get("parse") or {}).get("ocr_book")
                or full.name.lower().startswith("craig-") else "literature",
                imported_in=[ws for ws in WORKSPACES[:2] if WorkspaceContext(ws, root).lookup(sha)])
    return item, full, record


def legacy_library(root):
    items = []
    for full in sorted((root / "papers").rglob("*")):
        if full.suffix.lower() != ".pdf":
            continue
        try:
            items.append(legacy_item(root, full.relative_to(root).as_posix())[0])
        except (ValueError, OSError):
            continue
    return items
