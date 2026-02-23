"""PR creation via gh CLI."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from emons_runners.core.config import ConfigManager
from emons_runners.core.log import log_error, log_step, log_success


class PRCreator:
    """Create GitHub pull requests."""

    def __init__(self, config: ConfigManager) -> None:
        self.config = config

    def create(
        self,
        worktree_path: Path,
        jira_id: str,
        summary: str,
        description: str = "",
        base_branch: str | None = None,
    ) -> str:
        """Create a PR and return the URL."""
        if not base_branch:
            base_branch = self.config.get("pr.base_branch") or "dev"

        draft = (self.config.get("pr.draft") or "true").lower() == "true"

        title = f"{jira_id}: {summary}"
        if len(title) > 70:
            title = title[:67] + "..."

        body = (
            f"## Summary\n\n"
            f"Automated implementation for [{jira_id}].\n\n"
            f"{summary}\n\n"
            f"## Changes\n\n"
            f"{description or 'See commits for details.'}\n\n"
            f"## Test plan\n\n"
            f"- [ ] Lint passes\n"
            f"- [ ] Tests pass\n"
            f"- [ ] Manual review of implementation\n\n"
            f"---\n"
            f"Automated by `runner` (Emon's Runners) | Claude Code"
        )

        log_step("PR", f"Creating pull request: {title}")

        cmd = ["gh", "pr", "create", "--title", title, "--body", body, "--base", base_branch]
        if draft:
            cmd.append("--draft")

        result = subprocess.run(cmd, cwd=worktree_path, capture_output=True, text=True)

        if result.returncode != 0:
            log_error(f"Failed to create PR: {result.stderr}")
            raise RuntimeError(f"gh pr create failed: {result.stderr}")

        # Extract PR URL
        output = result.stdout + result.stderr
        match = re.search(r"https://\S+", output)
        pr_url = match.group(0) if match else output.strip().splitlines()[-1]

        log_success(f"PR created: {pr_url}")
        return pr_url
