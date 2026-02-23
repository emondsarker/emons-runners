"""Main Textual App — menu-driven TUI for Emon's Runners."""

from __future__ import annotations

from textual.app import App

from emons_runners.core.config import ConfigManager
from emons_runners.core.state import StateManager


class RunnerApp(App):
    """Emon's Runners TUI — menu-driven interface.

    Navigation:
        - Main menu is always the root screen
        - Escape from any sub-screen returns to menu
        - Hotkeys (W/V/C/M/S/Q) work from the menu
    """

    TITLE = "Emon's Runners"
    SUB_TITLE = "v1.0.0"
    CSS_PATH = "css/app.tcss"

    def __init__(self, initial_screen: str | None = None, **kwargs) -> None:
        super().__init__(**kwargs)
        self._initial_screen = initial_screen
        self._config = ConfigManager()
        self._config.init_dirs()
        self._state = StateManager(
            self._config.state_dir,
            self._config.queue_file,
            self._config.seen_tickets_file,
        )

    def on_mount(self) -> None:
        """Push the initial screen."""
        if self._initial_screen == "crab":
            from emons_runners.tui.screens.crab import CrabScreen
            self.push_screen(CrabScreen())
        else:
            from emons_runners.tui.screens.dashboard import DashboardScreen
            self.push_screen(DashboardScreen(self._config, self._state))
