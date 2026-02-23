"""Tmux session list widget."""

from __future__ import annotations

from textual.widgets import Static

from emons_runners.modules.tmux import TmuxManager


class SessionList(Static):
    """Displays active runner tmux sessions."""

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._sessions: list[str] = []

    def refresh_sessions(self) -> None:
        """Reload session list and re-render."""
        tmux = TmuxManager()
        self._sessions = tmux.list_sessions()
        self._render()

    def _render(self) -> None:
        if not self._sessions:
            self.update("[dim]No active runner sessions[/dim]")
            return

        lines = [f"[bold]Sessions ({len(self._sessions)})[/bold]\n"]
        for s in self._sessions:
            lines.append(f"  {s}")

        self.update("\n".join(lines))
