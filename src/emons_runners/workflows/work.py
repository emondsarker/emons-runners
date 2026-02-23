"""Full 10-step ticket lifecycle pipeline, resumable via StateManager."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from emons_runners.core.config import ConfigManager
from emons_runners.core.log import log_error, log_header, log_info, log_step, log_success, log_warn
from emons_runners.core.state import StateManager
from emons_runners.core.types import HookPoint, JiraIssue, WorkResult, WorkStage
from emons_runners.modules.claude import ClaudeInvoker
from emons_runners.modules.git import GitOperations, slugify
from emons_runners.modules.jira import JiraClient
from emons_runners.modules.plugins import PluginManager
from emons_runners.modules.pr import PRCreator
from emons_runners.modules.verify import Verifier


class WorkPipeline:
    """The 10-step ticket lifecycle: fetch -> implement -> PR."""

    def __init__(
        self,
        config: ConfigManager,
        state: StateManager,
        jira: JiraClient,
        git: GitOperations,
        claude: ClaudeInvoker,
        verifier: Verifier,
        pr_creator: PRCreator,
        plugins: PluginManager | None = None,
        on_step: Callable[[int, str], None] | None = None,
        on_output: Callable[[str], None] | None = None,
    ) -> None:
        self.config = config
        self.state = state
        self.jira = jira
        self.git = git
        self.claude = claude
        self.verifier = verifier
        self.pr_creator = pr_creator
        self.plugins = plugins
        self.on_step = on_step
        self.on_output = on_output

    def _step(self, num: int, desc: str) -> None:
        log_step(f"{num}/10", desc)
        if self.on_step:
            self.on_step(num, desc)

    async def execute(
        self,
        jira_id: str,
        skip_verify: bool = False,
        skip_pr: bool = False,
        skip_cleanup: bool = False,
        base_branch: str | None = None,
        max_turns: str | None = None,
        model: str | None = None,
        resume: bool = False,
    ) -> WorkResult:
        """Run the full pipeline. Returns WorkResult."""
        if not base_branch:
            base_branch = self.config.get("git.base_branch") or "dev"

        repo_root = self.git.get_repo_root()

        # Load plugins
        if self.plugins:
            self.plugins.load()

        log_header(f"Working on {jira_id}")

        # Resume support
        worktree_path: Path | None = None
        current_stage = WorkStage.INITIALIZED

        if resume and self.state.exists(jira_id):
            existing = self.state.get(jira_id)
            if existing:
                current_stage = existing.stage
                worktree_path = Path(existing.worktree_path)
                log_info(f"Resuming from stage: {current_stage.value}")
                if worktree_path and not worktree_path.is_dir():
                    log_warn("Resume worktree missing, starting fresh")
                    worktree_path = None
                    current_stage = WorkStage.INITIALIZED
                    resume = False
        else:
            resume = False

        try:
            # Step 1: Fetch ticket
            self._step(1, "Fetching ticket details from Jira")
            issue = await self.jira.get_issue(jira_id)

            if self.plugins:
                self.plugins.run_hooks(HookPoint.POST_ANALYZE, jira_id, issue.summary, issue.description)

            # Step 2: Create worktree
            slug = slugify(issue.summary)
            branch_name = f"feature/{jira_id}-{slug}"
            worktree_suffix = f"{jira_id}-{slug}"

            if worktree_path is None or not worktree_path.is_dir():
                self._step(2, "Creating worktree")
                worktree_path = self.git.create_worktree_locked(
                    repo_root, branch_name, worktree_suffix, base_branch,
                )
                self.state.create(jira_id, branch_name, str(worktree_path))
                current_stage = WorkStage.INITIALIZED
            else:
                self._step(2, "Using existing worktree")

            # Step 3: Environment
            self._step(3, "Environment configured")

            # Step 4: Install deps
            if current_stage.value in ("initialized", ""):
                self._step(4, "Installing dependencies")
                self.git.install_deps(worktree_path)
                self.state.update_stage(jira_id, WorkStage.DEPS_INSTALLED)
                current_stage = WorkStage.DEPS_INSTALLED
            else:
                self._step(4, "Dependencies already installed")

            # Step 5: Transition Jira
            if current_stage == WorkStage.DEPS_INSTALLED:
                self._step(5, "Transitioning ticket to In Progress")
                try:
                    await self.jira.transition(jira_id, "In Progress")
                except Exception:
                    log_warn(f"Could not transition {jira_id} (may already be in progress)")
                self.state.update_stage(jira_id, WorkStage.IN_PROGRESS)
                current_stage = WorkStage.IN_PROGRESS
            else:
                self._step(5, "Ticket already in progress")

            # Step 6: Claude implementation
            if current_stage in (WorkStage.IN_PROGRESS, WorkStage.DEPS_INSTALLED):
                self._step(6, "Building prompt and invoking Claude")
                prompt = self.claude.build_prompt(jira_id, issue.summary, issue.description)

                if self.plugins:
                    self.plugins.run_hooks(HookPoint.PRE_IMPLEMENT, jira_id, str(worktree_path))

                self.state.update_stage(jira_id, WorkStage.IMPLEMENTING)
                exit_code = self.claude.implement(
                    worktree_path, prompt, model, max_turns, self.on_output,
                )
                if exit_code != 0:
                    self.state.update(jira_id, error="Claude implementation failed", stage=WorkStage.FAILED.value)
                    return WorkResult(jira_id=jira_id, success=False, error="Claude implementation failed", stage=WorkStage.FAILED)

                if self.plugins:
                    self.plugins.run_hooks(HookPoint.POST_IMPLEMENT, jira_id, str(worktree_path))

                self.state.update_stage(jira_id, WorkStage.IMPLEMENTED)
                current_stage = WorkStage.IMPLEMENTED
            else:
                self._step(6, "Implementation already done")

            # Step 7: Verification
            if not skip_verify and current_stage in (WorkStage.IMPLEMENTED, WorkStage.VERIFYING, WorkStage.VERIFY_FAILED):
                self._step(7, "Running verification")
                self.state.update_stage(jira_id, WorkStage.VERIFYING)
                prompt = self.claude.build_prompt(jira_id, issue.summary, issue.description)

                max_retries = 2
                for retry in range(max_retries + 1):
                    vr = self.verifier.verify(worktree_path)
                    if vr.passed:
                        break
                    if retry < max_retries:
                        log_warn(f"Verification failed (attempt {retry + 1}/{max_retries}), retrying with Claude...")
                        self.claude.retry_with_errors(worktree_path, prompt, vr.errors, model, max_turns, self.on_output)
                    else:
                        log_error(f"Verification failed after {max_retries} retries")
                        self.state.update(jira_id, error="Verification failed after retries", stage=WorkStage.VERIFY_FAILED.value)
                        return WorkResult(jira_id=jira_id, success=False, error="Verification failed", stage=WorkStage.VERIFY_FAILED)

                self.state.update_stage(jira_id, WorkStage.VERIFIED)
                current_stage = WorkStage.VERIFIED
            elif skip_verify:
                self._step(7, "Skipping verification (--skip-verify)")
                self.state.update_stage(jira_id, WorkStage.VERIFIED)
                current_stage = WorkStage.VERIFIED
            else:
                self._step(7, "Already verified")

            # Step 8: Commit
            if current_stage == WorkStage.VERIFIED:
                self._step(8, "Committing changes")
                self.git.commit(worktree_path, jira_id, issue.summary)
                self.state.update_stage(jira_id, WorkStage.COMMITTED)
                current_stage = WorkStage.COMMITTED
            else:
                self._step(8, "Already committed")

            # Step 9: Push and PR
            pr_url: str | None = None
            if not skip_pr and current_stage == WorkStage.COMMITTED:
                self._step(9, "Pushing branch and creating PR")

                if self.plugins:
                    self.plugins.run_hooks(HookPoint.PRE_PR, jira_id, str(worktree_path))

                self.git.push(worktree_path, branch_name)
                pr_url = self.pr_creator.create(worktree_path, jira_id, issue.summary, issue.description, base_branch)

                self.state.update(jira_id, pr_url=pr_url, stage=WorkStage.PR_CREATED.value)
                current_stage = WorkStage.PR_CREATED

                # Update Jira
                try:
                    await self.jira.transition(jira_id, "PR")
                except Exception:
                    log_warn(f"Could not transition {jira_id} to PR")
                try:
                    await self.jira.add_comment(jira_id, f"PR created: {pr_url}")
                except Exception:
                    log_warn(f"Could not add PR comment to {jira_id}")
            elif skip_pr:
                self._step(9, "Skipping PR creation (--skip-pr)")
            else:
                self._step(9, "PR already created")

            # Step 10: Cleanup
            if not skip_cleanup:
                self._step(10, "Cleaning up worktree")
                self.git.remove_worktree(repo_root, worktree_path)
                self.state.remove(jira_id)
            else:
                self._step(10, "Skipping cleanup (--skip-cleanup)")

            log_success(f"Completed work on {jira_id}")
            if pr_url:
                log_info(f"PR: {pr_url}")

            return WorkResult(jira_id=jira_id, success=True, pr_url=pr_url, stage=current_stage)

        except Exception as exc:
            log_error(f"Pipeline failed for {jira_id}: {exc}")
            self.state.update(jira_id, error=str(exc), stage=WorkStage.FAILED.value)
            return WorkResult(jira_id=jira_id, success=False, error=str(exc), stage=WorkStage.FAILED)
