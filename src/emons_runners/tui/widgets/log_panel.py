"""Streaming log output widget."""

from __future__ import annotations

from textual.widgets import RichLog


class LogPanel(RichLog):
    """Streaming log output panel for work progress."""

    def __init__(self, **kwargs) -> None:
        super().__init__(highlight=True, markup=True, wrap=True, **kwargs)

    def append(self, text: str) -> None:
        """Append a line of output."""
        self.write(text)
