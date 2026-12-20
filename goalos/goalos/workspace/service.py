from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from goalos.config import settings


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
