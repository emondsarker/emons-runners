"""Work on tickets screen — quick ID input + scan table with multi-select."""

from __future__ import annotations

import asyncio

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Footer, Header, Input, Label, Static

from emons_runners.core.config import ConfigManager
from emons_runners.core.state import StateManager
from emons_runners.core.types import JiraIssue
from emons_runners.tui.widgets.ticket_table import TicketTable


class ScanScreen(Screen):
    """Work on tickets: quick ID entry + Jira ticket browser."""

    BINDINGS = [
        Binding("escape", "go_back", "Back to menu"),
        Binding("enter", "launch_work", "Work on selected", show=True),
    ]

    def __init__(self, config: ConfigManager, state: StateManager, **kwargs) -> None:
        super().__init__(**kwargs)
        self.config = config
        self.state_mgr = state
        self._tickets: list[JiraIssue] = []

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Vertical(classes="screen-container"):
            yield Static("[bold]Work on Tickets[/bold]", classes="screen-title")
            yield Label("Quick: Enter a JIRA ticket ID directly, or select from the table below")
            yield Input(placeholder="PAI-123", id="quick-input")
            yield Static("[dim]Loading tickets...[/dim]", id="loading-msg")
            yield TicketTable(id="ticket-table")
        yield Static("[Space] Toggle  [Enter] Work  [Esc] Back", id="status-bar")
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#ticket-table", TicketTable).display = False
        self.query_one("#quick-input", Input).focus()
        # Fetch tickets in background
        self.run_worker(self._fetch_tickets())

    async def _fetch_tickets(self) -> None:
        """Fetch tickets from Jira."""
        try:
            from emons_runners.modules.jira import JiraClient
            rc = self.config.load()
            jira = JiraClient(rc.jira_base_url, rc.jira_email, rc.jira_api_token.get_secret_value())

            project_key = self.config.get("jira.project_key") or "PAI"
            jql = (
                f"project = {project_key} AND status = 'Open' "
                f"AND assignee is EMPTY AND sprint in openSprints() "
                f"ORDER BY priority DESC"
            )
            self._tickets = await jira.search(jql, limit=30)
            await jira.close()

            table = self.query_one("#ticket-table", TicketTable)
            table.load_tickets(self._tickets)
            table.display = True
            self.query_one("#loading-msg", Static).update(
                f"[dim]{len(self._tickets)} ticket(s) found. [Space] to select, [Enter] to work.[/dim]"
            )
        except Exception as exc:
            self.query_one("#loading-msg", Static).update(
                f"[red]Failed to fetch tickets: {exc}[/red]"
            )

    def on_input_submitted(self, event: Input.Submitted) -> None:
        """Handle quick ID input."""
        jira_id = event.value.strip().upper()
        if jira_id:
            self._launch_work([jira_id])

    def action_launch_work(self) -> None:
        """Launch work on selected tickets or quick input."""
        # Check quick input first
        quick = self.query_one("#quick-input", Input)
        if quick.value.strip():
            self._launch_work([quick.value.strip().upper()])
            return

        # Otherwise use table selection
        table = self.query_one("#ticket-table", TicketTable)
        keys = table.selected_keys
        if keys:
            self._launch_work(keys)
        else:
            self.query_one("#loading-msg", Static).update(
                "[yellow]Select tickets with [Space] or type an ID above[/yellow]"
            )

    def _launch_work(self, jira_ids: list[str]) -> None:
        """Launch tmux sessions for the given ticket IDs."""
        from emons_runners.modules.tmux import TmuxManager

        tmux = TmuxManager()
        launched: list[str] = []

        for jira_id in jira_ids:
            session = tmux.session_name(jira_id)
            cmd = f"runner work {jira_id} --in-tmux"
            if tmux.is_available():
                tmux.create_session(session, cmd)
                launched.append(jira_id)
            else:
                self.query_one("#loading-msg", Static).update(
                    "[red]tmux not available — cannot launch sessions[/red]"
                )
                return

        self.query_one("#loading-msg", Static).update(
            f"[green]Launched {len(launched)} worker(s): {', '.join(launched)}[/green]"
        )

    def action_go_back(self) -> None:
        self.app.pop_screen()
