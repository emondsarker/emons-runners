"""Queue viewer widget."""

from __future__ import annotations

from textual.widgets import Static

from emons_runners.core.state import QueueItem, StateManager


class QueuePanel(Static):
    """Displays the work queue."""

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._items: list[QueueItem] = []

    def refresh_queue(self, state_mgr: StateManager) -> None:
        """Reload queue from disk and re-render."""
        self._items = state_mgr.queue_list()
        self._render()

    def _render(self) -> None:
        pending = [i for i in self._items if i.status.value == "pending"]
        processing = [i for i in self._items if i.status.value == "processing"]

        if not pending and not processing:
            self.update("[dim]Queue empty[/dim]")
            return

        lines = [f"[bold]Queue[/bold]  Pending: {len(pending)}  Processing: {len(processing)}\n"]

        for item in pending:
            lines.append(f"  [yellow]pending[/yellow]     {item.jira_id:<12} {item.summary[:40]}")
        for item in processing:
            lines.append(f"  [cyan]processing[/cyan]  {item.jira_id:<12} {item.summary[:40]}")

        self.update("\n".join(lines))
