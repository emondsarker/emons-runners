"""AsyncRunner — subprocess management with streaming output."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from emons_runners.core.types import SubprocessResult


@dataclass
class AsyncRunner:
    """Run subprocesses asynchronously with real-time output callbacks."""

    cwd: Path | str | None = None
    env: dict[str, str] | None = None

    async def run(
        self,
        *args: str,
        stdin_text: str | None = None,
        on_stdout: Callable[[str], None] | None = None,
        on_stderr: Callable[[str], None] | None = None,
        timeout: float | None = None,
    ) -> SubprocessResult:
        """Execute a command, streaming stdout/stderr via callbacks.

        Args:
            *args: Command and arguments (e.g. ``"git", "status"``).
            stdin_text: Optional text to pipe to stdin.
            on_stdout: Called for each line of stdout.
            on_stderr: Called for each line of stderr.
            timeout: Optional timeout in seconds.

        Returns:
            SubprocessResult with returncode and captured output.
        """
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdin=asyncio.subprocess.PIPE if stdin_text else None,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=self.cwd,
            env=self.env,
        )

        stdout_lines: list[str] = []
        stderr_lines: list[str] = []

        async def _read_stream(
            stream: asyncio.StreamReader | None,
            buf: list[str],
            callback: Callable[[str], None] | None,
        ) -> None:
            if stream is None:
                return
            while True:
                line_bytes = await stream.readline()
                if not line_bytes:
                    break
                line = line_bytes.decode("utf-8", errors="replace").rstrip("\n")
                buf.append(line)
                if callback:
                    callback(line)

        if stdin_text is not None and proc.stdin:
            proc.stdin.write(stdin_text.encode())
            await proc.stdin.drain()
            proc.stdin.close()

        try:
            await asyncio.wait_for(
                asyncio.gather(
                    _read_stream(proc.stdout, stdout_lines, on_stdout),
                    _read_stream(proc.stderr, stderr_lines, on_stderr),
                    proc.wait(),
                ),
                timeout=timeout,
            )
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            stderr_lines.append(f"Process timed out after {timeout}s")

        return SubprocessResult(
            returncode=proc.returncode or -1,
            stdout="\n".join(stdout_lines),
            stderr="\n".join(stderr_lines),
        )

    async def run_shell(
        self,
        cmd: str,
        on_stdout: Callable[[str], None] | None = None,
        on_stderr: Callable[[str], None] | None = None,
        timeout: float | None = None,
    ) -> SubprocessResult:
        """Run a shell command string."""
        proc = await asyncio.create_subprocess_shell(
            cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=self.cwd,
            env=self.env,
        )

        stdout_lines: list[str] = []
        stderr_lines: list[str] = []

        async def _read(
            stream: asyncio.StreamReader | None,
            buf: list[str],
            cb: Callable[[str], None] | None,
        ) -> None:
            if stream is None:
                return
            while True:
                line_bytes = await stream.readline()
                if not line_bytes:
                    break
                line = line_bytes.decode("utf-8", errors="replace").rstrip("\n")
                buf.append(line)
                if cb:
                    cb(line)

        try:
            await asyncio.wait_for(
                asyncio.gather(
                    _read(proc.stdout, stdout_lines, on_stdout),
                    _read(proc.stderr, stderr_lines, on_stderr),
                    proc.wait(),
                ),
                timeout=timeout,
            )
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            stderr_lines.append(f"Process timed out after {timeout}s")

        return SubprocessResult(
            returncode=proc.returncode or -1,
            stdout="\n".join(stdout_lines),
            stderr="\n".join(stderr_lines),
        )
