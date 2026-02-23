"""Crab tracker screen — animated crabs monitoring Claude instances."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import Footer, Static

from emons_runners.tui.widgets.crab_canvas import CrabCanvas

SCAN_INTERVAL = 3.0
FRAME_INTERVAL = 0.1


class CrabScreen(Screen):
    """Full-screen animated crab tracker."""

    BINDINGS = [
        Binding("escape", "go_back", "Back to menu"),
        Binding("q", "go_back", "Quit", show=False),
    ]

    def compose(self) -> ComposeResult:
        yield Static(
            "[bold white on blue]  EMON'S CRAB TRACKER  [/]",
            id="crab-header",
        )
        yield Static("", id="crab-stats")
        yield CrabCanvas(id="crab-canvas")
        yield Footer()

    def on_mount(self) -> None:
        canvas = self.query_one(CrabCanvas)
        # Initial scan
        canvas.sync()
        canvas.tick()
        # Animation at ~10 FPS
        self.set_interval(FRAME_INTERVAL, self._on_tick)
        # Process scan every 3s
        self.set_interval(SCAN_INTERVAL, self._on_scan)

    def _on_tick(self) -> None:
        canvas = self.query_one(CrabCanvas)
        canvas.tick()
        total, active, idle = canvas.stats
        stats_bar = self.query_one("#crab-stats", Static)
        stats_bar.update(
            f"[white on blue] Instances: {total}  |  Active: {active}  |  Idle: {idle}  |  'Esc' back [/]"
        )

    def _on_scan(self) -> None:
        self.query_one(CrabCanvas).sync()

    def action_go_back(self) -> None:
        self.app.pop_screen()
