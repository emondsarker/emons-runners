"""Git worktree, commit, push operations."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from filelock import FileLock

from emons_runners.core.config import ConfigManager
from emons_runners.core.log import log_debug, log_error, log_info, log_step, log_success, log_warn


def slugify(text: str) -> str:
    """Convert text to a URL/branch-friendly slug."""
    slug = text.lower()
    slug = re.sub(r"[^a-z0-9]", "-", slug)
    slug = re.sub(r"-+", "-", slug)
    slug = slug.strip("-")
    return slug[:40]


class GitOperations:
    """Git worktree and branch operations."""

    def __init__(self, config: ConfigManager) -> None:
        self.config = config

    @staticmethod
    def get_repo_root() -> Path:
        """Find the git repository root."""
        result = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True, text=True,
        )
        if result.returncode != 0:
            raise RuntimeError("Not inside a git repository")
        root = Path(result.stdout.strip())
        if not (root / "package.json").exists():
            raise RuntimeError(f"Repository root does not contain package.json: {root}")
        return root

    def calc_port_offset(self, repo_root: Path) -> int:
        """Calculate port offset based on existing worktrees."""
        result = subprocess.run(
            ["git", "worktree", "list"],
            capture_output=True, text=True, cwd=repo_root,
        )
        count = len(result.stdout.strip().splitlines())
        return max(1, count)  # offset = number of worktrees (including main)

    def create_worktree(
        self,
        repo_root: Path,
        branch_name: str,
        worktree_suffix: str,
        base_branch: str | None = None,
    ) -> Path:
        """Create a git worktree with env setup."""
        if not base_branch:
            base_branch = self.config.get("git.base_branch") or "dev"

        repo_name = repo_root.name
        repo_parent = repo_root.parent
        worktree_path = repo_parent / f"{repo_name}-{worktree_suffix}"

        if worktree_path.is_dir():
            log_warn(f"Worktree already exists at {worktree_path}")
            return worktree_path

        port_offset = self.calc_port_offset(repo_root)
        backend_port = 3001 + port_offset
        frontend_port = 5173 + port_offset

        log_step("WORKTREE", f"Creating worktree at {worktree_path}")

        # Check if branch exists
        check = subprocess.run(
            ["git", "show-ref", "--verify", "--quiet", f"refs/heads/{branch_name}"],
            cwd=repo_root,
        )
        if check.returncode == 0:
            log_info(f"Branch {branch_name} already exists, checking out")
            subprocess.run(
                ["git", "worktree", "add", str(worktree_path), branch_name],
                cwd=repo_root, capture_output=True, check=True,
            )
        else:
            log_info(f"Creating new branch {branch_name} from origin/{base_branch}")
            subprocess.run(
                ["git", "fetch", "origin", base_branch, "--quiet"],
                cwd=repo_root, capture_output=True,
            )
            subprocess.run(
                ["git", "worktree", "add", "-b", branch_name, str(worktree_path), f"origin/{base_branch}"],
                cwd=repo_root, capture_output=True, check=True,
            )

        # Setup env files
        self._setup_env(repo_root, worktree_path, backend_port, frontend_port)

        # Write worktree info file
        info_lines = [
            f"WORKTREE_SUFFIX={worktree_suffix}",
            f"BRANCH_NAME={branch_name}",
            f"PORT_OFFSET={port_offset}",
            f"BACKEND_PORT={backend_port}",
            f"FRONTEND_PORT={frontend_port}",
            f"PARENT_REPO={repo_root}",
        ]
        (worktree_path / ".worktree-info").write_text("\n".join(info_lines) + "\n")

        log_success(f"Worktree created: {worktree_path} (ports: backend={backend_port}, frontend={frontend_port})")
        return worktree_path

    def create_worktree_locked(
        self,
        repo_root: Path,
        branch_name: str,
        worktree_suffix: str,
        base_branch: str | None = None,
    ) -> Path:
        """Create worktree with file-lock serialization for parallel safety."""
        lock_path = self.config.home / ".worktree.lock"
        self.config.home.mkdir(parents=True, exist_ok=True)
        with FileLock(str(lock_path)):
            return self.create_worktree(repo_root, branch_name, worktree_suffix, base_branch)

    def _setup_env(
        self,
        repo_root: Path,
        worktree_path: Path,
        backend_port: int,
        frontend_port: int,
    ) -> None:
        """Copy and patch .env.local files for the worktree."""
        # Backend .env.local
        backend_env = repo_root / "apps" / "backend" / ".env.local"
        if backend_env.is_file():
            dest = worktree_path / "apps" / "backend" / ".env.local"
            dest.parent.mkdir(parents=True, exist_ok=True)
            content = backend_env.read_text()
            content = re.sub(r"PORT=3\d+", f"PORT={backend_port}", content)
            dest.write_text(content)
            log_debug(f"Backend configured on port {backend_port}")
        else:
            log_warn("No backend .env.local found to copy")

        # Frontend .env.local
        frontend_env = repo_root / "apps" / "user-hub" / ".env.local"
        if frontend_env.is_file():
            dest = worktree_path / "apps" / "user-hub" / ".env.local"
            dest.parent.mkdir(parents=True, exist_ok=True)
            content = frontend_env.read_text()
            content = re.sub(r"localhost:3\d+", f"localhost:{backend_port}", content)
            dest.write_text(content)
            log_debug(f"Frontend configured to use backend on port {backend_port}")
        else:
            log_warn("No frontend .env.local found to copy")

        # Vite port override
        vite_env = worktree_path / "apps" / "user-hub" / ".env"
        vite_env.parent.mkdir(parents=True, exist_ok=True)
        vite_env.write_text(
            f"# Auto-generated port configuration for worktree\nVITE_PORT={frontend_port}\n"
        )

    @staticmethod
    def install_deps(worktree_path: Path) -> subprocess.CompletedProcess:
        """Run pnpm install --frozen-lockfile in the worktree."""
        log_step("DEPS", "Installing dependencies in worktree...")
        result = subprocess.run(
            ["pnpm", "install", "--frozen-lockfile"],
            cwd=worktree_path, capture_output=True, text=True,
        )
        if result.returncode == 0:
            log_success("Dependencies installed")
        else:
            log_error(f"pnpm install failed: {result.stderr[-500:]}")
        return result

    @staticmethod
    def commit(worktree_path: Path, jira_id: str, summary: str) -> bool:
        """Stage all changes and commit."""
        # Check for changes
        diff_result = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=worktree_path, capture_output=True, text=True,
        )
        if not diff_result.stdout.strip():
            log_warn("No changes to commit")
            return False

        subprocess.run(["git", "add", "-A"], cwd=worktree_path, check=True)

        short_summary = summary[:60].replace("\n", " ")
        commit_msg = (
            f"feat({jira_id}): {short_summary}\n\n"
            f"Automated implementation by Emon's Runners.\n\n"
            f"Co-Authored-By: Claude Opus 4.6 <noreply@anthropic.com>"
        )

        log_step("GIT", f"Committing: feat({jira_id}): {short_summary}")
        subprocess.run(
            ["git", "commit", "-m", commit_msg],
            cwd=worktree_path, check=True, capture_output=True,
        )
        log_success("Changes committed")
        return True

    @staticmethod
    def push(worktree_path: Path, branch_name: str | None = None) -> None:
        """Push branch to origin."""
        if not branch_name:
            result = subprocess.run(
                ["git", "branch", "--show-current"],
                cwd=worktree_path, capture_output=True, text=True,
            )
            branch_name = result.stdout.strip()

        log_step("GIT", f"Pushing branch {branch_name}")
        subprocess.run(
            ["git", "push", "-u", "origin", branch_name],
            cwd=worktree_path, check=True, capture_output=True, text=True,
        )
        log_success(f"Branch pushed: {branch_name}")

    @staticmethod
    def remove_worktree(repo_root: Path, worktree_path: Path) -> None:
        """Remove a worktree."""
        if not worktree_path.is_dir():
            log_warn(f"Worktree path does not exist: {worktree_path}")
            return

        log_step("CLEANUP", f"Removing worktree: {worktree_path}")
        result = subprocess.run(
            ["git", "worktree", "remove", str(worktree_path), "--force"],
            cwd=repo_root, capture_output=True,
        )
        if result.returncode != 0:
            log_warn("git worktree remove failed, cleaning up manually")
            import shutil
            shutil.rmtree(worktree_path, ignore_errors=True)
            subprocess.run(["git", "worktree", "prune"], cwd=repo_root)
        log_success("Worktree removed")
