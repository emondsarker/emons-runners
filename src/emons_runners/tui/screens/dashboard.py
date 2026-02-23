"""Main menu screen — the hub of the TUI."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Center, Vertical
from textual.screen import Screen
from textual.widgets import Footer, Header, Static

from emons_runners.core.config import ConfigManager
from emons_runners.core.state import StateManager
from emons_runners.modules.tmux import TmuxManager


class MenuItem(Static):
    """A single menu item that can be focused."""

    can_focus = True

    def __init__(self, hotkey: str, label: str, action: str, **kwargs) -> None:
        super().__init__(**kwargs)
        self.hotkey = hotkey
        self.label_text = label
        self.action_name = action
        self.add_class("menu-item")

    def render(self) -> str:
        return f"  [{self.hotkey}]  {self.label_text}"


class DashboardScreen(Screen):
    """Main menu with hotkey + arrow navigation and live status footer."""

    BINDINGS = [
        Binding("w", "menu_work", "Work", show=False),
        Binding("v", "menu_view", "View Tasks", show=False),
        Binding("c", "menu_crab", "Crab Rave", show=False),
        Binding("m", "menu_music", "Focus Music", show=False),
        Binding("s", "menu_settings", "Settings", show=False),
        Binding("q", "quit_app", "Quit", show=False),
        Binding("enter", "select_focused", "Select", show=False),
    ]

    def __init__(self, config: ConfigManager, state: StateManager, **kwargs) -> None:
        super().__init__(**kwargs)
        self.config = config
        self.state_mgr = state

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Center():
            with Vertical(id="menu-box"):
                yield Static("[bold]EMON'S RUNNERS[/bold]", id="menu-title")
                yield Static("v1.0.0", id="menu-version")
                yield MenuItem("W", "Work on tickets", "menu_work")
                yield MenuItem("V", "View tasks", "menu_view")
                yield MenuItem("C", "Crab rave", "menu_crab")
                yield MenuItem("M", "Focus music", "menu_music")
                yield MenuItem("S", "Settings", "menu_settings")
                yield MenuItem("Q", "Quit", "quit_app")
        yield Static("", id="status-bar")
        yield Footer()

    def on_mount(self) -> None:
        # Focus first menu item
        items = self.query(MenuItem)
        if items:
            items.first().focus()
        # Refresh status bar periodically
        self.set_interval(5, self._refresh_status)
        self._refresh_status()

    def _refresh_status(self) -> None:
        """Update the live status footer."""
        try:
            tmux = TmuxManager()
            session_count = len(tmux.list_sessions())
            queue_pending = self.state_mgr.queue_pending_count()
            states = self.state_mgr.list_all()

            from datetime import datetime
            now = datetime.now().strftime("%H:%M")

            parts = []
            if session_count:
                parts.append(f"Sessions: {session_count}")
            if states:
                parts.append(f"Active: {len(states)}")
            if queue_pending:
                parts.append(f"Queue: {queue_pending}")
            parts.append(now)

            bar = self.query_one("#status-bar", Static)
            bar.update("  |  ".join(parts))
        except Exception:
            pass

    # -- menu actions -------------------------------------------------------

    def action_select_focused(self) -> None:
        """Activate the focused menu item."""
        focused = self.focused
        if isinstance(focused, MenuItem):
            getattr(self, f"action_{focused.action_name}", lambda: None)()

    def action_menu_work(self) -> None:
        from emons_runners.tui.screens.scan import ScanScreen
        self.app.push_screen(ScanScreen(self.config, self.state_mgr))

    def action_menu_view(self) -> None:
        from emons_runners.tui.screens.work import ViewTasksScreen
        self.app.push_screen(ViewTasksScreen(self.config, self.state_mgr))

    def action_menu_crab(self) -> None:
        from emons_runners.tui.screens.crab import CrabScreen
        self.app.push_screen(CrabScreen())

    def action_menu_music(self) -> None:
        from emons_runners.tui.screens.music import MusicScreen
        self.app.push_screen(MusicScreen())

    def action_menu_settings(self) -> None:
        from emons_runners.tui.screens.config import ConfigScreen
        self.app.push_screen(ConfigScreen(self.config))

    def action_quit_app(self) -> None:
        self.app.exit()
