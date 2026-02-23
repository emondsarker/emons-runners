"""Settings screen — config viewer/editor."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import Screen
from textual.widgets import DataTable, Footer, Header, Static

from emons_runners.core.config import ConfigManager


class ConfigScreen(Screen):
    """Configuration viewer with key-value list."""

    BINDINGS = [
        Binding("escape", "go_back", "Back to menu"),
        Binding("r", "refresh", "Refresh"),
    ]

    def __init__(self, config: ConfigManager, **kwargs) -> None:
        super().__init__(**kwargs)
        self.config = config

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Vertical(classes="screen-container"):
            yield Static("[bold]Settings[/bold]", classes="screen-title")
            yield Static(f"[dim]Config dir: {self.config.home}[/dim]")
            yield DataTable(id="config-table")
        yield Static("[R] Refresh  [Esc] Back", id="status-bar")
        yield Footer()

    def on_mount(self) -> None:
        self._load_config()

    def _load_config(self) -> None:
        table = self.query_one("#config-table", DataTable)
        table.clear(columns=True)
        table.add_column("Key", key="key")
        table.add_column("Value", key="value")
        table.add_column("Source", key="source")

        all_cfg = self.config.list_all()
        for key, value in all_cfg.items():
            display_val = self.config.mask_value(key, value)
            # Determine source
            import os
            env_name = self.config._env_var_name(key)
            if os.environ.get(env_name):
                source = "env"
            elif self.config.is_secret(key):
                source = "secrets"
            elif value:
                source = "config"
            else:
                source = "default"

            table.add_row(key, display_val, source, key=key)

    def action_refresh(self) -> None:
        self._load_config()

    def action_go_back(self) -> None:
        self.app.pop_screen()
