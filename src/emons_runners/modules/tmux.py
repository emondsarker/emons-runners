"""Programmatic tmux control."""

from __future__ import annotations

import shutil
import subprocess

from emons_runners.core.log import log_debug, log_error, log_success, log_warn

SESSION_PREFIX = "runner"


class TmuxManager:
    """Manage tmux sessions for runner workers."""

    @staticmethod
    def is_available() -> bool:
        return shutil.which("tmux") is not None

    @staticmethod
    def session_name(jira_id: str) -> str:
        return f"{SESSION_PREFIX}-{jira_id}"

    def create_session(self, name: str, command: str) -> bool:
        """Create a detached tmux session running the given command."""
        if not self.is_available():
            log_warn("tmux not installed — cannot create session")
            return False

        # Kill existing session with same name
        if self._session_exists(name):
            log_warn(f"Session '{name}' already exists, killing it first")
            self.kill_session(name)

        subprocess.run(
            ["tmux", "new-session", "-d", "-s", name, command],
            check=True,
        )
        log_debug(f"Created tmux session: {name}")
        return True

    def kill_session(self, name: str) -> bool:
        """Kill a tmux session by name."""
        if not self.is_available():
            log_error("tmux not installed")
            return False

        if self._session_exists(name):
            subprocess.run(["tmux", "kill-session", "-t", name], check=True)
            log_success(f"Killed session: {name}")
            return True
        else:
            log_warn(f"Session not found: {name}")
            return False

    def kill_all(self) -> int:
        """Kill all runner sessions. Returns count of killed sessions."""
        sessions = self.list_sessions()
        count = 0
        for s in sessions:
            name = s.split(":")[0]
            if self.kill_session(name):
                count += 1
        return count

    def list_sessions(self) -> list[str]:
        """List all runner tmux sessions."""
        if not self.is_available():
            return []

        result = subprocess.run(
            ["tmux", "list-sessions", "-F",
             "#{session_name}: #{session_windows} windows (created #{session_created_string})"],
            capture_output=True, text=True,
        )
        if result.returncode != 0:
            return []

        return [
            line for line in result.stdout.strip().splitlines()
            if line.startswith(f"{SESSION_PREFIX}-")
        ]

    def send_command(self, name: str, command: str) -> bool:
        """Send a command to a running tmux session."""
        if not self.is_available():
            log_error("tmux not installed")
            return False

        if not self._session_exists(name):
            log_error(f"Session not found: {name}")
            return False

        subprocess.run(["tmux", "send-keys", "-t", name, command, "Enter"])
        return True

    def _session_exists(self, name: str) -> bool:
        result = subprocess.run(
            ["tmux", "has-session", "-t", name],
            capture_output=True,
        )
        return result.returncode == 0
