"""Configuration management.

Reads ``~/.emons-runners/config`` (key=value), ``secrets`` file, and env vars.
Precedence: RUNNER_* env vars > secrets > config > defaults.
Auto-migrates from ``~/.devops-agent/`` on first access.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any

from pydantic import BaseModel, SecretStr

from emons_runners.core.log import log_debug, log_info, log_success

# ---------------------------------------------------------------------------
# Defaults
# ---------------------------------------------------------------------------

DEFAULTS: dict[str, str] = {
    "jira.base_url": "",
    "jira.email": "",
    "jira.project_key": "PAI",
    "jira.default_jql": "",
    "git.base_branch": "dev",
    "claude.model": "opus",
    "claude.max_turns": "50",
    "pr.base_branch": "dev",
    "pr.draft": "true",
    "daemon.interval": "3600",
    "daemon.mode": "notify",
    "verify.lint": "true",
    "verify.test": "true",
}

SECRET_KEYS = {"jira.api_token"}


# ---------------------------------------------------------------------------
# Pydantic model (typed access)
# ---------------------------------------------------------------------------

class RunnerConfig(BaseModel):
    """Typed, validated runner configuration."""

    jira_base_url: str = ""
    jira_email: str = ""
    jira_project_key: str = "PAI"
    jira_default_jql: str = ""
    jira_api_token: SecretStr = SecretStr("")
    git_base_branch: str = "dev"
    claude_model: str = "opus"
    claude_max_turns: int = 50
    pr_base_branch: str = "dev"
    pr_draft: bool = True
    daemon_interval: int = 3600
    daemon_mode: str = "notify"
    verify_lint: bool = True
    verify_test: bool = True


# ---------------------------------------------------------------------------
# ConfigManager
# ---------------------------------------------------------------------------

class ConfigManager:
    """Load, get, set, and list configuration values."""

    def __init__(self, home: Path | None = None) -> None:
        self.home = home or Path(os.environ.get("RUNNER_HOME", Path.home() / ".emons-runners"))
        self.config_file = self.home / "config"
        self.secrets_file = self.home / "secrets"
        self.state_dir = self.home / "state"
        self.queue_file = self.home / "queue.json"
        self.seen_tickets_file = self.home / "state" / "seen-tickets.json"
        self.plugins_dir = self.home / "plugins"

    # -- initialisation -----------------------------------------------------

    def init_dirs(self) -> None:
        """Create config dirs, auto-migrate from ~/.devops-agent/ if needed."""
        old_home = Path.home() / ".devops-agent"
        if old_home.is_dir() and not self.home.is_dir():
            log_info("Migrating config from ~/.devops-agent/ to ~/.emons-runners/")
            self.home.mkdir(parents=True, exist_ok=True)
            for name in ("config", "secrets", "queue.json"):
                src = old_home / name
                if src.is_file():
                    shutil.copy2(src, self.home / name)
            for d in ("state", "plugins"):
                src = old_home / d
                if src.is_dir():
                    shutil.copytree(src, self.home / d, dirs_exist_ok=True)
            log_success("Config migrated from ~/.devops-agent/")

        self.home.mkdir(parents=True, exist_ok=True)
        self.state_dir.mkdir(parents=True, exist_ok=True)

        if not self.config_file.exists():
            self.config_file.touch()
        if not self.secrets_file.exists():
            self.secrets_file.touch()
            self.secrets_file.chmod(0o600)
        if not self.queue_file.exists():
            self.queue_file.write_text("[]")
        if not self.seen_tickets_file.exists():
            self.seen_tickets_file.write_text("{}")

    # -- read / write -------------------------------------------------------

    def _read_file(self, path: Path) -> dict[str, str]:
        """Parse a key=value file into a dict."""
        result: dict[str, str] = {}
        if not path.is_file():
            return result
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line:
                k, v = line.split("=", 1)
                result[k.strip()] = v.strip()
        return result

    @staticmethod
    def _env_var_name(key: str) -> str:
        """``jira.base_url`` -> ``RUNNER_JIRA_BASE_URL``."""
        return "RUNNER_" + key.upper().replace(".", "_")

    def get(self, key: str) -> str | None:
        """Get a config value with precedence: env > secrets > config > default."""
        # 1. Environment variable
        env_val = os.environ.get(self._env_var_name(key))
        if env_val:
            return env_val

        # 2. Secrets file
        if key in SECRET_KEYS:
            secrets = self._read_file(self.secrets_file)
            if key in secrets:
                return secrets[key]

        # 3. Config file
        config = self._read_file(self.config_file)
        if key in config:
            return config[key]

        # 4. Default
        return DEFAULTS.get(key)

    def set(self, key: str, value: str) -> None:
        """Set a config value in the appropriate file."""
        target = self.secrets_file if key in SECRET_KEYS else self.config_file
        self.init_dirs()

        # Remove existing entry
        lines: list[str] = []
        if target.is_file():
            for line in target.read_text().splitlines():
                stripped = line.strip()
                if stripped and not stripped.startswith("#") and "=" in stripped:
                    k = stripped.split("=", 1)[0].strip()
                    if k == key:
                        continue
                lines.append(line)

        lines.append(f"{key}={value}")
        target.write_text("\n".join(lines) + "\n")

        if target == self.secrets_file:
            self.secrets_file.chmod(0o600)

        log_debug(f"Set {key}")

    def list_all(self) -> dict[str, str | None]:
        """Return all config keys with their current values."""
        result: dict[str, str | None] = {}
        for key in sorted(DEFAULTS):
            result[key] = self.get(key)
        for key in sorted(SECRET_KEYS):
            result[key] = self.get(key)
        return result

    def validate(self) -> list[str]:
        """Check required config. Returns list of missing keys."""
        missing: list[str] = []
        for key in ("jira.base_url", "jira.email", "jira.api_token"):
            val = self.get(key)
            if not val:
                missing.append(key)
        return missing

    # -- typed access -------------------------------------------------------

    def load(self) -> RunnerConfig:
        """Load all config into a typed Pydantic model."""
        def _g(key: str) -> str:
            return self.get(key) or DEFAULTS.get(key, "")

        return RunnerConfig(
            jira_base_url=_g("jira.base_url"),
            jira_email=_g("jira.email"),
            jira_project_key=_g("jira.project_key"),
            jira_default_jql=_g("jira.default_jql"),
            jira_api_token=SecretStr(self.get("jira.api_token") or ""),
            git_base_branch=_g("git.base_branch"),
            claude_model=_g("claude.model"),
            claude_max_turns=int(_g("claude.max_turns") or "50"),
            pr_base_branch=_g("pr.base_branch"),
            pr_draft=_g("pr.draft").lower() == "true",
            daemon_interval=int(_g("daemon.interval") or "3600"),
            daemon_mode=_g("daemon.mode"),
            verify_lint=_g("verify.lint").lower() == "true",
            verify_test=_g("verify.test").lower() == "true",
        )

    def is_secret(self, key: str) -> bool:
        return key in SECRET_KEYS

    def mask_value(self, key: str, value: str | None) -> str:
        """Return masked value for display if it's a secret."""
        if value is None:
            return "(not set)"
        if key in SECRET_KEYS and value:
            return f"****{value[-4:]}"
        return value
