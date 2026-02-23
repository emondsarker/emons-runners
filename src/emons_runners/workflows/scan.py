"""Scan + interactive ticket selection workflow."""

from __future__ import annotations

from emons_runners.core.config import ConfigManager
from emons_runners.core.log import log_info, log_step
from emons_runners.core.types import JiraIssue
from emons_runners.modules.jira import JiraClient


class ScanWorkflow:
    """Fetch Jira tickets for selection."""

    def __init__(self, config: ConfigManager, jira: JiraClient) -> None:
        self.config = config
        self.jira = jira

    def build_jql(
        self,
        status: str | None = None,
        assignee: str | None = None,
        priority: str | None = None,
        jql: str | None = None,
    ) -> str:
        """Build JQL from filters or return provided JQL."""
        if jql:
            return jql

        project_key = self.config.get("jira.project_key") or "PAI"
        parts = [f"project = {project_key}"]

        if status:
            parts.append(f"status = '{status}'")
        else:
            parts.append("status = 'Open' AND sprint in openSprints()")

        if assignee:
            parts.append(f"assignee = '{assignee}'")
        else:
            parts.append("assignee is EMPTY")

        if priority:
            parts.append(f"priority = '{priority}'")

        parts.append("ORDER BY priority DESC")
        return " AND ".join(parts[:-1]) + " " + parts[-1]

    async def fetch_tickets(
        self,
        jql: str | None = None,
        limit: int = 20,
        **filters: str | None,
    ) -> list[JiraIssue]:
        """Fetch tickets from Jira."""
        query = self.build_jql(jql=jql, **filters)
        log_step("SCAN", f"Searching Jira: {query}")

        tickets = await self.jira.search(query, limit)
        log_info(f"Found {len(tickets)} ticket(s)")
        return tickets
