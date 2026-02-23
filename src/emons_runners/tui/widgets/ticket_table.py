"""Jira ticket DataTable with multi-select."""

from __future__ import annotations

from textual.widgets import DataTable

from emons_runners.core.types import JiraIssue

PRIORITY_COLORS = {
    "Highest": "red",
    "Critical": "red",
    "High": "yellow",
    "Medium": "cyan",
    "Low": "green",
    "Lowest": "green",
}


class TicketTable(DataTable):
    """DataTable for displaying and selecting Jira tickets."""

    BINDINGS = [
        ("space", "toggle_select", "Toggle select"),
    ]

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.cursor_type = "row"
        self._tickets: list[JiraIssue] = []
        self._selected: set[str] = set()

    def load_tickets(self, tickets: list[JiraIssue]) -> None:
        """Populate the table with tickets."""
        self._tickets = tickets
        self._selected.clear()
        self.clear(columns=True)

        self.add_column("", key="sel")
        self.add_column("Key", key="key")
        self.add_column("Priority", key="priority")
        self.add_column("Status", key="status")
        self.add_column("Type", key="type")
        self.add_column("Summary", key="summary")

        for ticket in tickets:
            self.add_row(
                "[ ]",
                ticket.key,
                ticket.priority,
                ticket.status,
                ticket.issue_type,
                ticket.summary[:55],
                key=ticket.key,
            )

    def action_toggle_select(self) -> None:
        """Toggle selection on the current row."""
        if self.cursor_row is None:
            return
        row_key = self._tickets[self.cursor_row].key

        if row_key in self._selected:
            self._selected.discard(row_key)
            self.update_cell(row_key, "sel", "[ ]")
        else:
            self._selected.add(row_key)
            self.update_cell(row_key, "sel", "[x]")

    @property
    def selected_tickets(self) -> list[JiraIssue]:
        """Return currently selected tickets."""
        return [t for t in self._tickets if t.key in self._selected]

    @property
    def selected_keys(self) -> list[str]:
        """Return keys of selected tickets."""
        return list(self._selected)
