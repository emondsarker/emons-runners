"""View tasks screen — active sessions + queue + status."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import Footer, Header, Static

from emons_runners.core.config import ConfigManager
from emons_runners.core.state import StateManager
from emons_runners.tui.widgets.queue_panel import QueuePanel
from emons_runners.tui.widgets.session_list import SessionList
from emons_runners.tui.widgets.status_panel import StatusPanel


class ViewTasksScreen(Screen):
    """Combined view: active work, sessions, and queue."""

    BINDINGS = [
        Binding("escape", "go_back", "Back to menu"),
        Binding("r", "refresh", "Refresh"),
        Binding("k", "kill_session", "Kill session"),
    ]

    def __init__(self, config: ConfigManager, state: StateManager, **kwargs) -> None:
        super().__init__(**kwargs)
        self.config = config
        self.state_mgr = state

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Vertical(classes="screen-container"):
            yield Static("[bold]View Tasks[/bold]", classes="screen-title")
            yield StatusPanel(id="sessions-panel")
            yield SessionList(id="session-list-widget")
            yield QueuePanel(id="queue-panel")
        yield Static("[R] Refresh  [K] Kill session  [Esc] Back", id="status-bar")
        yield Footer()

    def on_mount(self) -> None:
        self._refresh_all()
        self.set_interval(5, self._refresh_all)

    def _refresh_all(self) -> None:
        self.query_one(StatusPanel).refresh_states(self.state_mgr)
        self.query_one(SessionList).refresh_sessions()
        self.query_one(QueuePanel).refresh_queue(self.state_mgr)

    def action_refresh(self) -> None:
        self._refresh_all()

    def action_kill_session(self) -> None:
        """Kill all runner sessions."""
        from emons_runners.modules.tmux import TmuxManager
        tmux = TmuxManager()
        count = tmux.kill_all()
        self._refresh_all()

    def action_go_back(self) -> None:
        self.app.pop_screen()
