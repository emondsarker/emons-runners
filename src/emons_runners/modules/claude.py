"""Claude Code CLI invocation and prompt building."""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path

from emons_runners.core.config import ConfigManager
from emons_runners.core.log import log_error, log_info, log_step, log_success


class ClaudeInvoker:
    """Build prompts and invoke Claude Code CLI."""

    def __init__(self, config: ConfigManager) -> None:
        self.config = config
        self._runner_dir = Path(__file__).resolve().parent.parent.parent.parent
        self._prompt_template = self._runner_dir / "prompts" / "implement-ticket.md"

    def build_prompt(self, jira_id: str, summary: str, description: str) -> str:
        """Build implementation prompt from template."""
        if not self._prompt_template.is_file():
            raise FileNotFoundError(f"Prompt template not found: {self._prompt_template}")
        template = self._prompt_template.read_text()
        prompt = template.replace("{{JIRA_ID}}", jira_id)
        prompt = prompt.replace("{{TICKET_SUMMARY}}", summary)
        prompt = prompt.replace("{{TICKET_DESCRIPTION}}", description)
        return prompt

    def implement(
        self,
        worktree_path: Path,
        prompt: str,
        model: str | None = None,
        max_turns: str | None = None,
        on_output: Callable[[str], None] | None = None,
    ) -> int:
        """Run claude -p with the given prompt. Returns exit code."""
        if not model:
            model = self.config.get("claude.model") or "opus"
        if not max_turns:
            max_turns = self.config.get("claude.max_turns") or "50"

        log_step("CLAUDE", f"Invoking Claude Code (model={model}, max_turns={max_turns})")
        log_info(f"Working directory: {worktree_path}")

        # Write runner marker for crab tracker detection
        marker = worktree_path / ".runner-marker"
        marker.write_text(str(subprocess.os.getpid()))

        try:
            proc = subprocess.Popen(
                [
                    "claude", "-p",
                    "--model", model,
                    "--max-turns", max_turns,
                    "--dangerously-skip-permissions",
                    "--output-format", "json",
                    "--verbose",
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                cwd=worktree_path,
                text=True,
            )

            if proc.stdin:
                proc.stdin.write(prompt)
                proc.stdin.close()

            if proc.stdout:
                for line in proc.stdout:
                    line = line.rstrip("\n")
                    if on_output:
                        on_output(line)

            proc.wait()

            if proc.returncode != 0:
                log_error(f"Claude exited with code {proc.returncode}")
            else:
                log_success("Claude implementation complete")

            return proc.returncode or 0

        finally:
            marker.unlink(missing_ok=True)

    def retry_with_errors(
        self,
        worktree_path: Path,
        original_prompt: str,
        error_output: str,
        model: str | None = None,
        max_turns: str | None = None,
        on_output: Callable[[str], None] | None = None,
    ) -> int:
        """Retry implementation with error context."""
        truncated = "\n".join(error_output.splitlines()[:200])
        retry_prompt = (
            "The previous implementation attempt has verification errors. Please fix them.\n\n"
            "## Errors\n```\n"
            f"{truncated}\n"
            "```\n\n"
            "## Original Task\n"
            f"{original_prompt}\n\n"
            "Fix all the errors above. Run the linter and tests after fixing to verify."
        )

        log_step("CLAUDE", f"Retrying with error context (model={model or 'default'})")
        return self.implement(worktree_path, retry_prompt, model, max_turns, on_output)
