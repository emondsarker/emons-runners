"""Focus music screen — built-in terminal ambient tones."""

from __future__ import annotations

import asyncio
import sys

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Center, Vertical
from textual.screen import Screen
from textual.widgets import Footer, Header, Static


# Simple terminal bell patterns for ambient sound
# Each pattern is a list of (frequency_hint, duration_ms) tuples
# Since we can only do terminal bells, we use timing patterns
TONE_PATTERNS = {
    "rain": [0.8, 1.2, 0.5, 1.0, 0.7, 1.5, 0.3, 0.9],
    "pulse": [2.0, 2.0, 2.0, 2.0],
    "wind": [3.0, 1.5, 2.5, 1.0, 4.0, 0.5],
}


class MusicScreen(Screen):
    """Focus music with terminal ambient tones."""

    BINDINGS = [
        Binding("escape", "go_back", "Back to menu"),
        Binding("space", "toggle_music", "Play/Pause"),
        Binding("1", "pattern_rain", "Rain", show=False),
        Binding("2", "pattern_pulse", "Pulse", show=False),
        Binding("3", "pattern_wind", "Wind", show=False),
    ]

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._playing = False
        self._pattern = "rain"
        self._pattern_idx = 0
        self._timer_handle = None

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Center():
            with Vertical(id="menu-box"):
                yield Static("[bold]Focus Music[/bold]", classes="screen-title")
                yield Static("", id="music-status")
                yield Static(
                    "\n"
                    "  [1] Rain      Gentle random pings\n"
                    "  [2] Pulse     Steady rhythm\n"
                    "  [3] Wind      Slow, sparse bells\n"
                    "\n"
                    "  [Space] Play/Pause\n",
                )
        yield Static("[Space] Play/Pause  [1-3] Pattern  [Esc] Back", id="status-bar")
        yield Footer()

    def on_mount(self) -> None:
        self._update_display()

    def _update_display(self) -> None:
        status = self.query_one("#music-status", Static)
        if self._playing:
            status.update(f"[green]Playing: {self._pattern}[/green]")
        else:
            status.update("[dim]Paused[/dim]")

    def _play_tone(self) -> None:
        """Emit a terminal bell and schedule next tone."""
        if not self._playing:
            return

        # Terminal bell
        sys.stdout.write("\a")
        sys.stdout.flush()

        pattern = TONE_PATTERNS.get(self._pattern, TONE_PATTERNS["rain"])
        delay = pattern[self._pattern_idx % len(pattern)]
        self._pattern_idx += 1

        self._timer_handle = self.set_timer(delay, self._play_tone)

    def action_toggle_music(self) -> None:
        self._playing = not self._playing
        self._pattern_idx = 0
        if self._playing:
            self._play_tone()
        self._update_display()

    def action_pattern_rain(self) -> None:
        self._pattern = "rain"
        self._pattern_idx = 0
        self._update_display()

    def action_pattern_pulse(self) -> None:
        self._pattern = "pulse"
        self._pattern_idx = 0
        self._update_display()

    def action_pattern_wind(self) -> None:
        self._pattern = "wind"
        self._pattern_idx = 0
        self._update_display()

    def action_go_back(self) -> None:
        self._playing = False
        self.app.pop_screen()
