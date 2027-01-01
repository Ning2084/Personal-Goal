from __future__ import annotations

import asyncio
import logging
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from goalos.config import settings

log = logging.getLogger("goalos.sandbox")


class SandboxBackendError(RuntimeError):
    """验收要求 Docker Sandbox，禁止降级。"""


@dataclass
class SandboxResult:
    sandbox_id: str
    command: str
    exit_code: int
    stdout: str
    stderr: str
    duration_ms: int
    snapshot_path: str | None = None
    resource_usage: dict[str, Any] = field(default_factory=dict)
    backend: str = "docker"
    network_mode: str = "none"


@dataclass
class SandboxSession:
    id: str
    workdir: Path
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    network_enabled: bool = False
    cpu_limit: float = 1.0
    memory_mb: int = 512
    snapshots: list[str] = field(default_factory=list)


class SandboxManager:
    """验收默认：仅 Docker。仅 GOALOS_REQUIRE_STACK=false 时允许测试用 subprocess。"""

    def __init__(self, backend: str | None = None):
        preferred = backend or settings.sandbox_backend
        if preferred == "docker":
            if not shutil.which("docker"):
                raise SandboxBackendError("未找到 docker；验收禁止 subprocess 降级")
            self.backend = "docker"
        elif preferred == "subprocess" and not settings.require_stack:
            log.warning("subprocess sandbox 仅允许 REQUIRE_STACK=false（测试豁免）")
            self.backend = "subprocess"
        else:
            raise SandboxBackendError(
                f"验收 Sandbox 必须为 docker，当前={preferred}；禁止日常 subprocess"
            )
        self.sessions: dict[str, SandboxSession] = {}

    def create(self, mount_path: Path | None = None) -> SandboxSession:
        sid = f"sbx_{uuid4().hex[:10]}"
        if mount_path:
            workdir = mount_path
            workdir.mkdir(parents=True, exist_ok=True)
        else:
            workdir = Path(tempfile.mkdtemp(prefix=f"goalos_{sid}_"))
        session = SandboxSession(
            id=sid,
            workdir=workdir,
            cpu_limit=settings.sandbox_cpu,
            memory_mb=settings.sandbox_memory_mb,
            network_enabled=settings.sandbox_network_mode != "none",
        )
        self.sessions[sid] = session
        return session

    def destroy(self, sandbox_id: str) -> None:
        session = self.sessions.pop(sandbox_id, None)
        if session and session.workdir.exists() and str(session.workdir).startswith(tempfile.gettempdir()):
            shutil.rmtree(session.workdir, ignore_errors=True)

    def snapshot(self, sandbox_id: str) -> str:
        session = self.sessions[sandbox_id]
        snap_dir = session.workdir / ".snapshots"
        snap_dir.mkdir(exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        snap_path = snap_dir / f"{stamp}"
        # 目录级快照：复制工作区（排除 .snapshots 自身）
        archive = snap_dir / f"{stamp}.tgz"
        subprocess.run(
            ["tar", "-czf", str(archive), "-C", str(session.workdir), "."],
            check=False,
            capture_output=True,
        )
        if not archive.exists():
            # Windows 无 tar 时退化为文件清单 + 关键文件拷贝
            files = sorted(
                p.relative_to(session.workdir).as_posix()
                for p in session.workdir.rglob("*")
                if p.is_file() and ".snapshots" not in p.parts
            )
            manifest = snap_dir / f"{stamp}.txt"
            manifest.write_text("\n".join(files), encoding="utf-8")
            session.snapshots.append(str(manifest))
            return str(manifest)
        session.snapshots.append(str(archive))
        return str(archive)

    def restore(self, sandbox_id: str, snapshot_path: str) -> bool:
        session = self.sessions.get(sandbox_id)
        if not session:
            return False
        path = Path(snapshot_path)
        if not path.exists():
            return False
        if path.suffix == ".tgz":
            subprocess.run(
                ["tar", "-xzf", str(path), "-C", str(session.workdir)],
                check=False,
                capture_output=True,
            )
        session.snapshots.append(str(path))
        return True

    async def exec(
        self,
        sandbox_id: str,
        command: str,
        timeout_seconds: int = 60,
        network_enabled: bool | None = None,
    ) -> SandboxResult:
        session = self.sessions.get(sandbox_id)
        if not session:
            session = self.create()
            sandbox_id = session.id

        if network_enabled is not None:
            session.network_enabled = network_enabled

        started = datetime.now(timezone.utc)
        if self.backend == "docker":
            result = await self._exec_docker(session, command, timeout_seconds)
        else:
            result = await self._exec_subprocess(session, command, timeout_seconds)
        duration = int((datetime.now(timezone.utc) - started).total_seconds() * 1000)
        snap = self.snapshot(sandbox_id)
        return SandboxResult(
            sandbox_id=sandbox_id,
            command=command,
            exit_code=result["exit_code"],
            stdout=result["stdout"][:20_000],
            stderr=result["stderr"][:20_000],
            duration_ms=duration,
            snapshot_path=snap,
            resource_usage={"memory_mb_limit": session.memory_mb, "cpu_limit": session.cpu_limit},
            backend=self.backend,
            network_mode="bridge" if session.network_enabled else "none",
        )

    async def _exec_subprocess(self, session: SandboxSession, command: str, timeout_seconds: int) -> dict[str, Any]:
        def _run() -> dict[str, Any]:
            try:
                proc = subprocess.run(
                    command,
                    shell=True,
                    cwd=str(session.workdir),
                    capture_output=True,
                    text=True,
                    timeout=timeout_seconds,
                )
                return {"exit_code": proc.returncode, "stdout": proc.stdout or "", "stderr": proc.stderr or ""}
            except subprocess.TimeoutExpired as exc:
                return {
                    "exit_code": 124,
                    "stdout": (exc.stdout or b"").decode() if isinstance(exc.stdout, bytes) else (exc.stdout or ""),
                    "stderr": f"timeout after {timeout_seconds}s",
                }

        return await asyncio.to_thread(_run)

    async def _exec_docker(self, session: SandboxSession, command: str, timeout_seconds: int) -> dict[str, Any]:
        network = "bridge" if session.network_enabled else "none"
        docker_cmd = [
            "docker",
            "run",
            "--rm",
            f"--network={network}",
            f"--memory={session.memory_mb}m",
            f"--cpus={session.cpu_limit}",
            "--pids-limit",
            "128",
            "-v",
            f"{session.workdir.resolve()}:/workspace",
            "-w",
            "/workspace",
            settings.docker_image,
            "sh",
            "-lc",
            command,
        ]

        def _run() -> dict[str, Any]:
            try:
                proc = subprocess.run(docker_cmd, capture_output=True, text=True, timeout=timeout_seconds)
                return {"exit_code": proc.returncode, "stdout": proc.stdout or "", "stderr": proc.stderr or ""}
            except subprocess.TimeoutExpired:
                return {"exit_code": 124, "stdout": "", "stderr": f"docker timeout after {timeout_seconds}s"}

        return await asyncio.to_thread(_run)

    async def place_text(self, sandbox_id: str, relative: str, content: str, timeout_seconds: int = 60) -> SandboxResult:
        """在沙箱里把文本写入工作区。宿主机只放暂存文件，落盘由沙箱进程完成。"""
        session = self.sessions.get(sandbox_id)
        if not session:
            raise SandboxBackendError(f"sandbox 不存在: {sandbox_id}")
        rel = relative.replace("\\", "/").lstrip("/")
        if not rel or ".." in rel.split("/"):
            raise SandboxBackendError("非法沙箱路径")
        token = uuid4().hex
        incoming = session.workdir / ".incoming"
        incoming.mkdir(parents=True, exist_ok=True)
        (incoming / token).write_text(content, encoding="utf-8")
        if self.backend == "subprocess":
            dst = session.workdir.joinpath(*rel.split("/"))
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text((incoming / token).read_text(encoding="utf-8"), encoding="utf-8")
            (incoming / token).unlink(missing_ok=True)
            return SandboxResult(
                sandbox_id=sandbox_id,
                command=f"write {rel}",
                exit_code=0,
                stdout="",
                stderr="",
                duration_ms=0,
                backend=self.backend,
            )
        command = (
                "python -c \"import pathlib; "
                f"src=pathlib.Path('/workspace/.incoming/{token}'); "
                f"dst=pathlib.Path('/workspace/{rel}'); "
                "dst.parent.mkdir(parents=True, exist_ok=True); "
                "dst.write_text(src.read_text(encoding='utf-8'), encoding='utf-8'); "
                "src.unlink()\""
            )
        return await self.exec(sandbox_id, command, timeout_seconds=timeout_seconds)
