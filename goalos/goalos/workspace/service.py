from __future__ import annotations

import hashlib
import json
import logging
import shutil
from pathlib import Path
from typing import Any

from goalos.config import settings

log = logging.getLogger("goalos.workspace")


class WorkspaceService:
    """Per-goal isolated workspace with versioned file ops."""

    def __init__(self, root: Path | None = None):
        self.root = root or settings.workspace_root
        self.root.mkdir(parents=True, exist_ok=True)

    def ensure(self, goal_id: str) -> Path:
        path = self.root / goal_id
        for sub in [
            "inputs",
            "research",
            "code",
            "experiments",
            "artifacts",
            "evidence",
            "memory",
            "logs",
            ".meta",
        ]:
            (path / sub).mkdir(parents=True, exist_ok=True)
        manifest = path / ".meta" / "manifest.json"
        if not manifest.exists():
            manifest.write_text(json.dumps({"goal_id": goal_id, "files": {}}, indent=2), encoding="utf-8")
        return path

    def resolve(self, goal_id: str, relative: str) -> Path:
        base = self.ensure(goal_id).resolve()
        target = (base / relative).resolve()
        if not str(target).startswith(str(base)):
            raise ValueError("path escapes workspace")
        return target

    def write(self, goal_id: str, relative: str, content: str, source: str = "agent") -> dict[str, Any]:
        path = self.resolve(goal_id, relative)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        self._track(goal_id, relative, digest, source)
        return {"path": relative, "sha256": digest, "bytes": len(content.encode("utf-8")), "source": source}

    async def write_isolated(self, goal_id: str, relative: str, content: str, source: str = "agent") -> dict[str, Any]:
        """命令和文件落盘走 Sandbox。失败时在验收模式下抛出。"""
        from goalos.sandbox.manager import SandboxManager

        base = self.ensure(goal_id)
        manager = SandboxManager()
        session = manager.create(base)
        result = await manager.place_text(session.id, relative, content)
        if result.exit_code != 0:
            raise RuntimeError(result.stderr or "沙箱写入失败")
        path = self.resolve(goal_id, relative)
        written = path.read_text(encoding="utf-8") if path.exists() else content
        digest = hashlib.sha256(written.encode("utf-8")).hexdigest()
        self._track(goal_id, relative, digest, source)
        return {
            "path": relative,
            "sha256": digest,
            "bytes": len(written.encode("utf-8")),
            "source": source,
            "sandbox_id": result.sandbox_id,
            "backend": result.backend,
        }

    def read(self, goal_id: str, relative: str) -> dict[str, Any]:
        path = self.resolve(goal_id, relative)
        if not path.exists():
            return {"path": relative, "exists": False, "content": None}
        content = path.read_text(encoding="utf-8")
        return {
            "path": relative,
            "exists": True,
            "content": content,
            "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
        }

    def list_files(self, goal_id: str, relative: str = ".") -> list[str]:
        base = self.resolve(goal_id, relative)
        if not base.exists():
            return []
        return sorted(p.relative_to(self.ensure(goal_id)).as_posix() for p in base.rglob("*") if p.is_file())

    def _track(self, goal_id: str, relative: str, digest: str, source: str) -> None:
        manifest_path = self.ensure(goal_id) / ".meta" / "manifest.json"
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        entry = data["files"].get(relative, {"versions": []})
        entry["versions"].append({"sha256": digest, "source": source})
        entry["latest"] = digest
        data["files"][relative] = entry
        manifest_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def remove(self, goal_id: str) -> bool:
        """删除任务对应的磁盘工作区（任务删除级联时调用）。"""
        path = (self.root / goal_id).resolve()
        root = self.root.resolve()
        if not str(path).startswith(str(root)) or path == root:
            return False
        if not path.exists():
            return False
        shutil.rmtree(path, ignore_errors=True)
        log.info("workspace removed goal=%s", goal_id)
        return True
