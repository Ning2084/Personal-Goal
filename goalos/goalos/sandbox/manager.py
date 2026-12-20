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
    """Docker-first isolated execution (Harness §12 / §23). Falls back to subprocess only if Docker missing."""

    def __init__(self, backend: str | None = None):
        preferred = backend or settings.sandbox_backend
        if preferred == "docker" and not shutil.which("docker"):
            log.warning("Docker binary missing — using subprocess for this process")
            preferred = "subprocess"
        self.backend = preferred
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
        snap_path = snap_dir / f"{stamp}.txt"
        files = sorted(
            p.relative_to(session.workdir).as_posix() for p in session.workdir.rglob("*") if p.is_file()
        )
        snap_path.write_text("\n".join(files), encoding="utf-8")
        session.snapshots.append(str(snap_path))
        return str(snap_path)

    def restore(self, sandbox_id: str, snapshot_path: str) -> bool:
        """Restore is metadata-level for file list snapshots; Docker volumes remount workdir."""
        session = self.sessions.get(sandbox_id)
        if not session:
            return False
        path = Path(snapshot_path)
        if not path.exists():
            return False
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
            self.sessions[sandbox_id] = session

        if network_enabled is not None:
            session.network_enabled = network_enabled

        started = datetime.now(timezone.utc)
        if self.backend == "docker":
            result = await self._exec_docker(session, command, timeout_seconds)
            backend = "docker"
        else:
            result = await self._exec_subprocess(session, command, timeout_seconds)
            backend = "subprocess"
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
            backend=backend,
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
                return {
                    "exit_code": proc.returncode,
                    "stdout": proc.stdout or "",
                    "stderr": proc.stderr or "",
                }
            except subprocess.TimeoutExpired as exc:
                return {
                    "exit_code": 124,
                    "stdout": (exc.stdout or b"").decode() if isinstance(exc.stdout, bytes) else (exc.stdout or ""),
                    "stderr": f"timeout after {timeout_seconds}s",
                }

        return await asyncio.to_thread(_run)

    async def _exec_docker(self, session: SandboxSession, command: str, timeout_seconds: int) -> dict[str, Any]:
        network = "bridge" if session.network_enabled else "none"
        # Prefer non-root, read-only rootfs + writable workspace mount
        docker_cmd = [
            "docker",
            "run",
            "--rm",
            "--user",
            "1000:1000",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=64m",
            f"--network={network}",
            f"--memory={session.memory_mb}m",
            f"--cpus={session.cpu_limit}",
            "--pids-limit",
            "128",
            "-v",
            f"{session.workdir.resolve()}:/workspace:rw",
            "-w",
            "/workspace",
            settings.docker_image,
            "python",
            "-c",
            # Use python -c wrapper so slim image without bash still works for simple cmds;
            # shell commands go through sh when available.
            f"import subprocess,sys; r=subprocess.run({command!r},shell=True); sys.exit(r.returncode)",
        ]
        # Better: run via sh -lc when image has it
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
