"""Plain terminal interactive mode — no GUI, just Rich text and input."""

from __future__ import annotations

import asyncio
import os
import sys
import time

from rich.console import Console
from rich.prompt import Prompt
from rich.table import Table

from emons_runners.core.config import ConfigManager
from emons_runners.core.log import log_error, log_info, log_success, log_warn
from emons_runners.core.state import StateManager
from emons_runners.core.types import JiraIssue


console = Console()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _clear() -> None:
    os.system("clear" if os.name != "nt" else "cls")


def _read_key() -> str:
    """Read a single keypress (no enter needed)."""
    import termios
    import tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        ch = sys.stdin.read(1)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
    return ch


def _header() -> None:
    """Print the app header."""
    console.print()
    console.print(
        "[bold white]  Emon's Runners[/bold white]  [dim]v1.0.0[/dim]"
    )
    console.print("[dim]  " + "─" * 40 + "[/dim]")
    console.print()


def _status_line(cfg: ConfigManager, state: StateManager) -> str:
    """Build a compact status line."""
    from emons_runners.modules.tmux import TmuxManager
    from datetime import datetime

    parts: list[str] = []
    try:
        tmux = TmuxManager()
        sessions = tmux.list_sessions()
        if sessions:
            parts.append(f"sessions:{len(sessions)}")
    except Exception:
        pass

    try:
        states = state.list_all()
        if states:
            parts.append(f"active:{len(states)}")
        pending = state.queue_pending_count()
        if pending:
            parts.append(f"queue:{pending}")
    except Exception:
        pass

    parts.append(datetime.now().strftime("%H:%M"))
    return "  ".join(parts)


# ---------------------------------------------------------------------------
# Menu actions
# ---------------------------------------------------------------------------

def _action_work(cfg: ConfigManager, state: StateManager) -> None:
    """Work on tickets — quick ID or scan."""
    _clear()
    _header()
    console.print("  [bold]Work on Tickets[/bold]")
    console.print()
    console.print("  Enter a JIRA ticket ID, or type [cyan]scan[/cyan] to browse tickets.")
    console.print("  Type [dim]back[/dim] to return to menu.")
    console.print()

    while True:
        choice = Prompt.ask("  [cyan]ticket id / scan[/cyan]", default="back")
        choice = choice.strip()

        if choice.lower() in ("back", "b", ""):
            return

        if choice.lower() == "scan":
            _scan_tickets(cfg, state)
            return

        # Treat as JIRA ID
        jira_id = choice.upper()
        _launch_work(cfg, [jira_id])
        return


def _scan_tickets(cfg: ConfigManager, state: StateManager) -> None:
    """Fetch and display tickets for selection."""
    console.print()
    console.print("  [dim]Fetching tickets from Jira...[/dim]")

    from emons_runners.modules.jira import JiraClient

    rc = cfg.load()
    jira = JiraClient(rc.jira_base_url, rc.jira_email, rc.jira_api_token.get_secret_value())
    project_key = cfg.get("jira.project_key") or "PAI"
    jql = (
        f"project = {project_key} AND status = 'Open' "
        f"AND assignee is EMPTY AND sprint in openSprints() "
        f"ORDER BY priority DESC"
    )

    async def _fetch() -> list[JiraIssue]:
        tickets = await jira.search(jql, limit=30)
        await jira.close()
        return tickets

    try:
        tickets = asyncio.run(_fetch())
    except Exception as exc:
        log_error(f"Failed to fetch tickets: {exc}")
        return

    if not tickets:
        log_info("No tickets found")
        return

    # Display table
    table = Table(title=f"  {len(tickets)} Ticket(s)")
    table.add_column("#", style="dim", width=4)
    table.add_column("Key", style="bold")
    table.add_column("Pri")
    table.add_column("Status")
    table.add_column("Type")
    table.add_column("Summary")

    for i, t in enumerate(tickets, 1):
        pri_style = {
            "Highest": "red", "High": "yellow",
            "Medium": "cyan", "Low": "green",
        }.get(t.priority, "")
        table.add_row(
            str(i),
            t.key,
            f"[{pri_style}]{t.priority}[/]",
            t.status,
            t.issue_type,
            t.summary[:55],
        )

    console.print()
    console.print(table)
    console.print()
    console.print("  Enter ticket numbers (comma-separated), IDs, or [dim]back[/dim]")
    console.print("  Example: [cyan]1,3,5[/cyan] or [cyan]PAI-123[/cyan]")
    console.print()

    sel = Prompt.ask("  [cyan]select[/cyan]", default="back")
    if sel.lower() in ("back", "b", ""):
        return

    # Parse selection
    selected_ids: list[str] = []
    for part in sel.split(","):
        part = part.strip()
        if part.isdigit():
            idx = int(part) - 1
            if 0 <= idx < len(tickets):
                selected_ids.append(tickets[idx].key)
        elif part.upper().startswith("PAI-") or "-" in part:
            selected_ids.append(part.upper())

    if selected_ids:
        _launch_work(cfg, selected_ids)
    else:
        log_warn("No valid tickets selected")


def _launch_work(cfg: ConfigManager, jira_ids: list[str]) -> None:
    """Launch tmux work sessions for selected tickets."""
    from emons_runners.modules.tmux import TmuxManager

    tmux = TmuxManager()
    if not tmux.is_available():
        log_error("tmux not available — cannot launch sessions")
        return

    launched: list[str] = []
    for jira_id in jira_ids:
        session = tmux.session_name(jira_id)
        cmd = f"runner work {jira_id} --in-tmux"
        tmux.create_session(session, cmd)
        launched.append(jira_id)

    console.print()
    log_success(f"Launched {len(launched)} worker(s): {', '.join(launched)}")
    for jid in launched:
        console.print(f"  [dim]tmux attach -t runner-{jid}[/dim]")
    console.print()
    Prompt.ask("  [dim]Press Enter to continue[/dim]", default="")


def _action_view_tasks(cfg: ConfigManager, state: StateManager) -> None:
    """View active work, sessions, and queue."""
    _clear()
    _header()
    console.print("  [bold]View Tasks[/bold]")
    console.print()

    # In-progress work
    states = state.list_all()
    if states:
        table = Table(title="  In-Progress Work")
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
                s.branch.split("/")[-1][:30] if s.branch else "",
                f"[{stage_style}]{s.stage.value}[/]",
                s.started_at[:19] if s.started_at else "",
            )
        console.print(table)
    else:
        console.print("  [dim]No work in progress[/dim]")

    console.print()

    # Sessions
    from emons_runners.modules.tmux import TmuxManager
    tmux = TmuxManager()
    sessions = tmux.list_sessions()
    if sessions:
        console.print("  [bold]Runner Sessions[/bold]")
        for s in sessions:
            console.print(f"    {s}")
    else:
        console.print("  [dim]No active runner sessions[/dim]")

    console.print()

    # Queue
    pending = state.queue_pending_count()
    processing = state.queue_processing_count()
    if pending or processing:
        console.print(f"  [bold]Queue[/bold]  Pending: {pending}  Processing: {processing}")
    else:
        console.print("  [dim]Queue empty[/dim]")

    console.print()
    console.print("  [dim][K] Kill all sessions  [Enter] Back[/dim]")
    console.print()

    choice = Prompt.ask("  [cyan]action[/cyan]", default="back")
    if choice.lower() == "k":
        count = tmux.kill_all()
        if count:
            log_success(f"Killed {count} session(s)")
        else:
            log_info("No sessions to kill")
        Prompt.ask("  [dim]Press Enter to continue[/dim]", default="")


def _action_crab(cfg: ConfigManager, state: StateManager) -> None:
    """Launch the curses-based crab tracker."""
    from emons_runners.crab_curses import run_crab_tracker
    run_crab_tracker()



def _action_settings(cfg: ConfigManager, state: StateManager) -> None:
    """Display configuration."""
    _clear()
    _header()
    console.print("  [bold]Settings[/bold]")
    console.print(f"  [dim]Config dir: {cfg.home}[/dim]")
    console.print()

    all_cfg = cfg.list_all()
    table = Table()
    table.add_column("Key", style="cyan")
    table.add_column("Value")
    table.add_column("Source", style="dim")

    for key, value in all_cfg.items():
        display_val = cfg.mask_value(key, value)
        env_name = cfg._env_var_name(key)
        if os.environ.get(env_name):
            source = "env"
        elif cfg.is_secret(key):
            source = "secrets"
        elif value:
            source = "config"
        else:
            source = "default"
        table.add_row(key, display_val, source)

    console.print(table)
    console.print()
    console.print("  [dim][E] Edit config  [Enter] Back[/dim]")
    console.print()

    choice = Prompt.ask("  [cyan]action[/cyan]", default="back")
    if choice.lower() == "e":
        _edit_config(cfg)


def _edit_config(cfg: ConfigManager) -> None:
    """Interactive config editing."""
    console.print()
    console.print("  Enter key=value pairs. Type [dim]done[/dim] when finished.")
    console.print()

    while True:
        line = Prompt.ask("  [cyan]key=value[/cyan]", default="done")
        if line.lower() in ("done", "d", ""):
            return
        if "=" in line:
            key, _, val = line.partition("=")
            key = key.strip()
            val = val.strip()
            cfg.set(key, val)
            log_success(f"Set {key}")
        else:
            log_warn("Format: key=value")


# ---------------------------------------------------------------------------
# Main menu loop
# ---------------------------------------------------------------------------

MENU_ITEMS = [
    ("w", "Work on tickets", _action_work),
    ("v", "View tasks", _action_view_tasks),
    ("c", "Crab rave", _action_crab),
    ("s", "Settings", _action_settings),
    ("q", "Quit", None),
]


def run_interactive(cfg: ConfigManager, state: StateManager) -> None:
    """Main interactive menu loop — like Claude Code, just terminal text."""
    while True:
        _clear()
        _header()

        # Status
        status = _status_line(cfg, state)
        console.print(f"  [dim]{status}[/dim]")
        console.print()

        # Menu
        for key, label, _ in MENU_ITEMS:
            console.print(f"  [bold cyan]{key}[/bold cyan]  {label}")
        console.print()

        choice = Prompt.ask("  [cyan]>[/cyan]", default="q")
        choice = choice.strip().lower()

        if choice == "q":
            console.print()
            console.print("  [dim]bye[/dim]")
            console.print()
            return

        for key, _, action in MENU_ITEMS:
            if choice == key and action is not None:
                try:
                    action(cfg, state)
                except KeyboardInterrupt:
                    pass
                break
        else:
            if choice != "q":
                log_warn(f"Unknown option: {choice}")
                time.sleep(0.5)
