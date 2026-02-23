"""Parallel batch processing — launch tmux sessions for multiple tickets."""

from __future__ import annotations

from pathlib import Path

from emons_runners.core.config import ConfigManager
from emons_runners.core.log import log_header, log_info, log_step
from emons_runners.modules.jira import JiraClient
from emons_runners.modules.tmux import TmuxManager
from emons_runners.workflows.scan import ScanWorkflow


class WorkAllWorkflow:
    """Fetch tickets and launch parallel workers."""

    def __init__(
        self,
        config: ConfigManager,
        jira: JiraClient,
        tmux: TmuxManager,
    ) -> None:
        self.config = config
        self.jira = jira
        self.tmux = tmux
        self.scanner = ScanWorkflow(config, jira)

    async def execute(
        self,
        jql: str | None = None,
        limit: int = 50,
        work_flags: list[str] | None = None,
    ) -> list[str]:
        """Fetch tickets and launch tmux sessions. Returns list of launched ticket keys."""
        if not jql:
            project_key = self.config.get("jira.project_key") or "PAI"
            jql = (
                f"project = {project_key} AND status = 'Open' AND "
                f"assignee is EMPTY AND sprint in openSprints() ORDER BY priority DESC"
            )

        tickets = await self.scanner.fetch_tickets(jql=jql, limit=limit)
        if not tickets:
            log_info("No TODO tickets found")
            return []

        log_header("Launching parallel workers")

        flags_str = " ".join(work_flags or [])
        launched: list[str] = []

        for ticket in tickets:
            session = self.tmux.session_name(ticket.key)
            cmd = f"runner work {ticket.key} --in-tmux {flags_str}".strip()
            self.tmux.create_session(session, cmd)
            log_info(f"Launched: {session}")
            launched.append(ticket.key)

        log_info(f"All {len(launched)} workers launched in tmux sessions.")
        log_info("View sessions: runner sessions")
        log_info("Track crabs:   runner crab")

        return launched
