"""Status panel showing in-progress work."""

from __future__ import annotations

from textual.widgets import Static

from emons_runners.core.state import StateManager, TicketState

STAGE_STYLES = {
    "implementing": "[yellow]",
    "verifying": "[cyan]",
    "pr_created": "[green]",
    "failed": "[red]",
    "verified": "[green]",
}


class StatusPanel(Static):
    """Displays in-progress work from state files."""

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._states: list[TicketState] = []

    def refresh_states(self, state_mgr: StateManager) -> None:
        """Reload state from disk and re-render."""
        self._states = state_mgr.list_all()
        self._render()

    def _render(self) -> None:
        if not self._states:
            self.update("[dim]No work in progress[/dim]")
            return

        lines = ["[bold]Active Work[/bold]\n"]
        for s in self._states:
            style = STAGE_STYLES.get(s.stage.value, "")
            close = "[/]" if style else ""
            branch_short = s.branch.split("/")[-1][:28]
            lines.append(
                f"  {s.jira_id:<12} {branch_short:<30} "
                f"{style}{s.stage.value:<14}{close} {s.started_at[:16]}"
            )

        self.update("\n".join(lines))
