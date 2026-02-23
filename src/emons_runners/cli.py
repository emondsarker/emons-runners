"""Typer CLI entry point — every subcommand works headless (no TUI needed)."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

import emons_runners
from emons_runners.core.config import ConfigManager, SECRET_KEYS
from emons_runners.core.log import log_error, log_info, log_success, log_warn
from emons_runners.core.state import StateManager
from emons_runners.core.types import QueueStatus
from emons_runners.licensing.exceptions import LicenseError
from emons_runners.licensing.verify import LicenseManager

app = typer.Typer(
    name="runner",
    help="Emon's Runners — Automated Jira-to-PR workflow CLI",
    no_args_is_help=True,
    add_completion=True,
)

console = Console()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _config() -> ConfigManager:
    cfg = ConfigManager()
    cfg.init_dirs()
    return cfg


def _state(cfg: ConfigManager) -> StateManager:
    return StateManager(cfg.state_dir, cfg.queue_file, cfg.seen_tickets_file)


def _check_license(cfg: ConfigManager) -> None:
    """Verify license at startup. Skip if no public key is embedded."""
    public_key = Path(__file__).parent / "licensing" / "public_key.pem"
    if not public_key.is_file():
        return  # No license enforcement (dev mode)

    license_path = cfg.home / "license.key"
    mgr = LicenseManager(public_key)
    try:
        info = mgr.load_from_file(license_path)
        log_info(f"Licensed to: {info.licensee} <{info.email}>")
    except LicenseError as exc:
        log_error(f"License error: {exc}")
        log_info("Run 'runner activate <key>' to activate your license.")
        raise typer.Exit(1)


def _jira_client(cfg: ConfigManager):
    """Create a JiraClient from config."""
    from emons_runners.modules.jira import JiraClient
    rc = cfg.load()
    return JiraClient(rc.jira_base_url, rc.jira_email, rc.jira_api_token.get_secret_value())


def _validate_config(cfg: ConfigManager) -> None:
    missing = cfg.validate()
    if missing:
        for key in missing:
            log_error(f"Required config missing: {key}")
        log_info("Run 'runner config init' to configure.")
        raise typer.Exit(1)


# ---------------------------------------------------------------------------
# Startup callback
# ---------------------------------------------------------------------------

@app.callback()
def main_callback() -> None:
    """Emon's Runners — Automated Jira-to-PR workflow CLI."""
    pass  # License check done per-command that needs it


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

@app.command()
def version() -> None:
    """Show version information."""
    console.print(f"Emon's Runners v{emons_runners.__version__}")


@app.command()
def activate(key: str = typer.Argument(..., help="License key string")) -> None:
    """Activate a license key."""
    cfg = _config()
    public_key = Path(__file__).parent / "licensing" / "public_key.pem"

    if not public_key.is_file():
        log_warn("No public key found — license system not configured.")
        return

    mgr = LicenseManager(public_key)
    try:
        info = mgr.verify(key)
    except LicenseError as exc:
        log_error(f"Invalid license: {exc}")
        raise typer.Exit(1)

    license_path = cfg.home / "license.key"
    license_path.write_text(key)
    log_success(f"License activated for: {info.licensee} <{info.email}>")
    if info.expires_at:
        log_info(f"Expires: {info.expires_at}")
    else:
        log_info("Lifetime license")


@app.command()
def scan(
    status: Optional[str] = typer.Option(None, help="Filter by Jira status"),
    assignee: Optional[str] = typer.Option(None, help="Filter by assignee"),
    priority: Optional[str] = typer.Option(None, help="Filter by priority"),
    limit: int = typer.Option(20, help="Max tickets to fetch"),
    jql: Optional[str] = typer.Option(None, help="Custom JQL query"),
    json_output: bool = typer.Option(False, "--json", help="Output as JSON"),
) -> None:
    """Fetch and display Jira tickets."""
    cfg = _config()
    _check_license(cfg)
    _validate_config(cfg)

    jira = _jira_client(cfg)

    async def _run():
        from emons_runners.workflows.scan import ScanWorkflow
        scanner = ScanWorkflow(cfg, jira)
        tickets = await scanner.fetch_tickets(
            jql=jql, limit=limit, status=status, assignee=assignee, priority=priority,
        )
        await jira.close()

        if not tickets:
            log_info("No tickets found")
            return

        if json_output:
            import json as json_mod
            console.print_json(json_mod.dumps([
                {"key": t.key, "summary": t.summary, "status": t.status,
                 "priority": t.priority, "type": t.issue_type}
                for t in tickets
            ]))
            return

        table = Table(title="Jira Tickets")
        table.add_column("Key", style="bold")
        table.add_column("Priority")
        table.add_column("Status")
        table.add_column("Type")
        table.add_column("Summary")

        for t in tickets:
            pri_style = {"Highest": "red", "High": "yellow", "Medium": "cyan", "Low": "green"}.get(t.priority, "")
            table.add_row(t.key, f"[{pri_style}]{t.priority}[/]", t.status, t.issue_type, t.summary[:60])

        console.print(table)

    asyncio.run(_run())


@app.command()
def work(
    jira_id: str = typer.Argument(..., help="Jira ticket ID (e.g. PAI-123)"),
    skip_verify: bool = typer.Option(False, help="Skip lint+test verification"),
    skip_pr: bool = typer.Option(False, help="Skip PR creation"),
    skip_cleanup: bool = typer.Option(False, help="Keep worktree after completion"),
    base_branch: Optional[str] = typer.Option(None, help="Base branch for worktree"),
    max_turns: Optional[str] = typer.Option(None, help="Claude max turns"),
    model: Optional[str] = typer.Option(None, help="Claude model"),
    resume: bool = typer.Option(False, help="Resume from last stage"),
    in_tmux: bool = typer.Option(False, "--in-tmux", hidden=True),
) -> None:
    """Full lifecycle: ticket -> implementation -> PR."""
    cfg = _config()
    _check_license(cfg)
    _validate_config(cfg)

    from emons_runners.modules.claude import ClaudeInvoker
    from emons_runners.modules.git import GitOperations
    from emons_runners.modules.plugins import PluginManager
    from emons_runners.modules.pr import PRCreator
    from emons_runners.modules.tmux import TmuxManager
    from emons_runners.modules.verify import Verifier
    from emons_runners.workflows.work import WorkPipeline

    # If not in tmux, wrap in a tmux session
    tmux = TmuxManager()
    if not in_tmux and tmux.is_available():
        session = tmux.session_name(jira_id)
        flags = ["--in-tmux"]
        if skip_verify:
            flags.append("--skip-verify")
        if skip_pr:
            flags.append("--skip-pr")
        if skip_cleanup:
            flags.append("--skip-cleanup")
        if base_branch:
            flags.extend(["--base-branch", base_branch])
        if max_turns:
            flags.extend(["--max-turns", max_turns])
        if model:
            flags.extend(["--model", model])
        if resume:
            flags.append("--resume")

        cmd = f"runner work {jira_id} {' '.join(flags)}"
        log_info(f"Launching tmux session: {session}")
        tmux.create_session(session, cmd)
        log_success(f"Runner session started: {session}")
        log_info(f"Attach with: tmux attach -t {session}")
        return

    jira = _jira_client(cfg)
    state = _state(cfg)
    git = GitOperations(cfg)
    claude = ClaudeInvoker(cfg)
    verifier = Verifier(cfg)
    pr_creator = PRCreator(cfg)
    plugins = PluginManager(cfg.plugins_dir)

    pipeline = WorkPipeline(
        config=cfg, state=state, jira=jira, git=git,
        claude=claude, verifier=verifier, pr_creator=pr_creator, plugins=plugins,
    )

    async def _run():
        result = await pipeline.execute(
            jira_id=jira_id,
            skip_verify=skip_verify,
            skip_pr=skip_pr,
            skip_cleanup=skip_cleanup,
            base_branch=base_branch,
            max_turns=max_turns,
            model=model,
            resume=resume,
        )
        await jira.close()
        if not result.success:
            raise typer.Exit(1)

    asyncio.run(_run())


@app.command(name="work-all")
def work_all(
    limit: int = typer.Option(50, help="Max tickets to fetch"),
    jql: Optional[str] = typer.Option(None, help="Custom JQL query"),
    yes: bool = typer.Option(False, "-y", "--yes", help="Skip confirmation"),
    skip_verify: bool = typer.Option(False, help="Skip verification"),
    skip_pr: bool = typer.Option(False, help="Skip PR creation"),
    skip_cleanup: bool = typer.Option(False, help="Keep worktrees"),
    base_branch: Optional[str] = typer.Option(None, help="Base branch"),
    max_turns: Optional[str] = typer.Option(None, help="Claude max turns"),
    model_name: Optional[str] = typer.Option(None, "--model", help="Claude model"),
) -> None:
    """Fetch all unassigned TODO tickets and work on them in parallel."""
    cfg = _config()
    _check_license(cfg)
    _validate_config(cfg)

    from emons_runners.modules.tmux import TmuxManager
    from emons_runners.workflows.work_all import WorkAllWorkflow

    jira = _jira_client(cfg)
    tmux = TmuxManager()

    flags: list[str] = []
    if skip_verify:
        flags.append("--skip-verify")
    if skip_pr:
        flags.append("--skip-pr")
    if skip_cleanup:
        flags.append("--skip-cleanup")
    if base_branch:
        flags.extend(["--base-branch", base_branch])
    if max_turns:
        flags.extend(["--max-turns", max_turns])
    if model_name:
        flags.extend(["--model", model_name])

    async def _run():
        wf = WorkAllWorkflow(cfg, jira, tmux)
        await wf.execute(jql=jql, limit=limit, work_flags=flags)
        await jira.close()

    asyncio.run(_run())


@app.command(name="status")
def status_cmd() -> None:
    """Show all in-progress work, queue, and sessions."""
    cfg = _config()
    state = _state(cfg)

    from emons_runners.modules.tmux import TmuxManager

    # In-progress work
    states = state.list_all()
    table = Table(title="In-Progress Work")
    table.add_column("JIRA ID", style="bold")
    table.add_column("Branch")
    table.add_column("Stage")
    table.add_column("Started")

    for s in states:
        stage_style = {
            "implementing": "yellow", "verifying": "cyan",
            "pr_created": "green", "failed": "red",
        }.get(s.stage.value, "")
        table.add_row(
            s.jira_id,
            s.branch.split("/")[-1][:30],
            f"[{stage_style}]{s.stage.value}[/]",
            s.started_at[:19],
        )

    if not states:
        table.add_row("[dim]No work in progress[/]", "", "", "")

    console.print(table)

    # Queue
    pending = state.queue_pending_count()
    processing = state.queue_processing_count()
    if pending > 0 or processing > 0:
        console.print(f"\n[bold]Queue[/bold]  Pending: {pending}  Processing: {processing}")

    # Tmux sessions
    tmux = TmuxManager()
    sessions = tmux.list_sessions()
    if sessions:
        console.print(f"\n[bold]Runner Sessions[/bold]")
        for s in sessions:
            console.print(f"  {s}")


@app.command()
def config(
    subcmd: str = typer.Argument("list", help="Subcommand: init, set, get, list"),
    key: Optional[str] = typer.Argument(None, help="Config key"),
    value: Optional[str] = typer.Argument(None, help="Config value (for set)"),
) -> None:
    """Manage configuration (init, set, get, list)."""
    cfg = _config()

    if subcmd == "init":
        # Interactive init via Rich prompts
        from rich.prompt import Prompt
        cfg.init_dirs()
        console.print("[bold]Emon's Runners Configuration[/bold]\n")
        console.print(f"Config stored at: {cfg.home}\n")

        for k, prompt_text, is_secret in [
            ("jira.base_url", "Jira base URL", False),
            ("jira.email", "Jira email", False),
            ("jira.api_token", "Jira API token", True),
            ("jira.project_key", "Jira project key", False),
            ("git.base_branch", "Git base branch", False),
            ("claude.model", "Claude model", False),
            ("daemon.mode", "Daemon mode (notify/auto-queue/interactive)", False),
        ]:
            current = cfg.get(k) or ""
            default = current if current else None
            val = Prompt.ask(f"[cyan]{prompt_text}[/]", default=default, password=is_secret)
            if val:
                cfg.set(k, val)

        log_success("Configuration saved!")

    elif subcmd == "set":
        if not key or value is None:
            log_error("Usage: runner config set <key> <value>")
            raise typer.Exit(1)
        cfg.set(key, value)
        log_success(f"Set {key}")

    elif subcmd == "get":
        if not key:
            log_error("Usage: runner config get <key>")
            raise typer.Exit(1)
        val = cfg.get(key)
        console.print(val if val else "(not set)")

    else:  # list
        all_cfg = cfg.list_all()
        table = Table(title="Configuration")
        table.add_column("Key", style="cyan")
        table.add_column("Value")
        for k, v in all_cfg.items():
            table.add_row(k, cfg.mask_value(k, v))
        console.print(table)


@app.command()
def daemon(
    interval: Optional[int] = typer.Option(None, help="Scan interval in seconds"),
    mode: Optional[str] = typer.Option(None, help="Mode: notify, auto-queue, interactive"),
) -> None:
    """Run scheduled ticket scanning."""
    cfg = _config()
    _check_license(cfg)
    _validate_config(cfg)

    from emons_runners.workflows.daemon import DaemonWorkflow

    jira = _jira_client(cfg)
    state = _state(cfg)
    wf = DaemonWorkflow(cfg, state, jira)
    asyncio.run(wf.run(interval=interval, mode=mode))


@app.command(name="run-queue")
def run_queue(
    parallel: int = typer.Option(1, help="Number of parallel workers"),
) -> None:
    """Process queued tickets."""
    cfg = _config()
    _check_license(cfg)
    _validate_config(cfg)

    from emons_runners.modules.tmux import TmuxManager
    from emons_runners.workflows.queue import QueueWorkflow

    state = _state(cfg)
    tmux = TmuxManager()
    wf = QueueWorkflow(cfg, state, tmux)
    wf.process(parallel=parallel)


@app.command()
def cleanup() -> None:
    """Remove stale worktrees and state."""
    cfg = _config()
    from emons_runners.modules.git import GitOperations

    git = GitOperations(cfg)
    repo_root = git.get_repo_root()

    import subprocess
    result = subprocess.run(
        ["git", "worktree", "list"],
        cwd=repo_root, capture_output=True, text=True,
    )
    lines = result.stdout.strip().splitlines()[1:]  # Skip main
    if not lines:
        log_info("No additional worktrees found")
        return

    console.print("[bold]Worktrees:[/bold]")
    for i, line in enumerate(lines, 1):
        console.print(f"  {i}) {line}")

    from rich.prompt import Prompt
    selection = Prompt.ask("\n[yellow]Remove which? (numbers/all/none)[/]", default="none")

    if selection == "none":
        return

    paths = [line.split()[0] for line in lines]
    to_remove: list[str] = []

    if selection == "all":
        to_remove = paths
    else:
        for num_str in selection.split():
            if num_str.isdigit():
                idx = int(num_str) - 1
                if 0 <= idx < len(paths):
                    to_remove.append(paths[idx])

    for path in to_remove:
        git.remove_worktree(repo_root, Path(path))

    subprocess.run(["git", "worktree", "prune"], cwd=repo_root)
    log_success("Cleanup complete")


@app.command()
def sessions(
    subcmd: str = typer.Argument("list", help="Subcommand: list, kill, kill-all"),
    target: Optional[str] = typer.Argument(None, help="Session name or JIRA ID"),
) -> None:
    """List/kill tmux runner sessions."""
    from emons_runners.modules.tmux import TmuxManager

    tmux = TmuxManager()

    if subcmd == "list":
        sess = tmux.list_sessions()
        if not sess:
            log_info("No active runner sessions")
            return
        console.print("[bold]Runner Sessions[/bold]")
        for s in sess:
            console.print(f"  {s}")

    elif subcmd == "kill":
        if not target:
            log_error("Usage: runner sessions kill <session-name|JIRA-ID>")
            raise typer.Exit(1)
        name = target if target.startswith("runner-") else f"runner-{target}"
        tmux.kill_session(name)

    elif subcmd == "kill-all":
        count = tmux.kill_all()
        if count:
            log_success(f"Killed {count} runner session(s)")
        else:
            log_info("No active runner sessions")


@app.command()
def crab() -> None:
    """Launch the crab tracker (monitors Claude instances)."""
    from emons_runners.crab_curses import run_crab_tracker
    run_crab_tracker()


@app.command()
def tui() -> None:
    """Launch the interactive terminal dashboard."""
    cfg = _config()
    _check_license(cfg)
    state = _state(cfg)
    from emons_runners.interactive import run_interactive
    run_interactive(cfg, state)
