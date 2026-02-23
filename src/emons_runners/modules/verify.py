"""Lint + test verification."""

from __future__ import annotations

import subprocess
from pathlib import Path

from emons_runners.core.config import ConfigManager
from emons_runners.core.log import log_error, log_step, log_success
from emons_runners.core.types import VerifyResult


class Verifier:
    """Run lint and tests against a worktree."""

    def __init__(self, config: ConfigManager) -> None:
        self.config = config

    def verify(self, worktree_path: Path) -> VerifyResult:
        """Run lint + tests. Returns VerifyResult."""
        cfg = self.config.load()
        errors: list[str] = []
        lint_passed = True
        test_passed = True

        # Lint
        if cfg.verify_lint:
            log_step("VERIFY", "Running linter...")
            lint_ok, lint_err = self._run_lint(worktree_path)
            if not lint_ok:
                lint_passed = False
                errors.append(f"=== LINT ERRORS ===\n{lint_err}")
                log_error("Lint failed")
            else:
                log_success("Lint passed")

        # Tests
        if cfg.verify_test:
            log_step("VERIFY", "Running tests...")
            test_ok, test_err = self._run_tests(worktree_path)
            if not test_ok:
                test_passed = False
                errors.append(f"=== TEST ERRORS ===\n{test_err}")
                log_error("Tests failed")
            else:
                log_success("Tests passed")

        return VerifyResult(
            passed=lint_passed and test_passed,
            lint_passed=lint_passed,
            test_passed=test_passed,
            errors="\n\n".join(errors),
        )

    @staticmethod
    def _run_lint(worktree_path: Path) -> tuple[bool, str]:
        output_parts: list[str] = []
        ok = True

        for app in ("apps/backend", "apps/user-hub"):
            app_path = worktree_path / app
            if not app_path.is_dir():
                continue
            result = subprocess.run(
                ["pnpm", "lint"],
                cwd=app_path, capture_output=True, text=True,
            )
            output_parts.append(result.stdout + result.stderr)
            if result.returncode != 0:
                ok = False

        return ok, "\n".join(output_parts)

    @staticmethod
    def _run_tests(worktree_path: Path) -> tuple[bool, str]:
        output_parts: list[str] = []
        ok = True

        for app in ("apps/backend", "apps/user-hub"):
            app_path = worktree_path / app
            if not app_path.is_dir():
                continue
            result = subprocess.run(
                ["pnpm", "test"],
                cwd=app_path, capture_output=True, text=True,
            )
            output_parts.append(result.stdout + result.stderr)
            if result.returncode != 0:
                ok = False

        return ok, "\n".join(output_parts)
