"""Periodic Jira scanning daemon."""

from __future__ import annotations

import asyncio
import shutil
import subprocess
from datetime import datetime

from emons_runners.core.config import ConfigManager
from emons_runners.core.log import log_error, log_header, log_info, log_step, log_warn
from emons_runners.core.state import StateManager
from emons_runners.core.types import DaemonMode
from emons_runners.modules.jira import JiraClient


class DaemonWorkflow:
    """Periodically scan Jira for new tickets."""

    def __init__(
        self,
        config: ConfigManager,
        state: StateManager,
        jira: JiraClient,
    ) -> None:
        self.config = config
        self.state = state
        self.jira = jira

    async def run(
        self,
        interval: int | None = None,
        mode: str | None = None,
    ) -> None:
        """Run the daemon loop. Blocks forever (Ctrl+C to stop)."""
        if interval is None:
            interval = int(self.config.get("daemon.interval") or "3600")
        if mode is None:
            mode = self.config.get("daemon.mode") or "notify"

        log_header("Emon's Runners Daemon")
        log_info(f"Interval: {interval}s | Mode: {mode}")
        log_info("Press Ctrl+C to stop")

        while True:
            now = datetime.now().strftime("%H:%M:%S")
            log_step("DAEMON", f"Scanning for new tickets... ({now})")

            try:
                project_key = self.config.get("jira.project_key") or "PAI"
                jql = (
                    f"project = {project_key} AND assignee is EMPTY "
                    f"AND status = 'Open' AND sprint in openSprints() ORDER BY priority DESC"
                )
                tickets = await self.jira.search(jql, limit=50)
            except Exception as exc:
                log_error(f"Failed to fetch tickets: {exc}, will retry next interval")
                await asyncio.sleep(interval)
                continue

            new_tickets: list[str] = []
            for ticket in tickets:
                if self.state.seen_is_new(ticket.key):
                    new_tickets.append(ticket.key)
                    self.state.seen_mark(ticket.key)

            if not new_tickets:
                log_info("No new tickets found")
            else:
                log_info(f"Found {len(new_tickets)} new ticket(s): {', '.join(new_tickets)}")

                if mode == DaemonMode.NOTIFY.value:
                    if shutil.which("notify-send"):
                        subprocess.run(
                            ["notify-send", "Emon's Runners", f"New tickets: {', '.join(new_tickets)}"],
                            capture_output=True,
                        )
                elif mode == DaemonMode.AUTO_QUEUE.value:
                    for key in new_tickets:
                        self.state.queue_add(key)
                        log_info(f"Queued: {key}")
                elif mode == DaemonMode.INTERACTIVE.value:
                    log_warn(f"New tickets need review: {', '.join(new_tickets)}")
                    log_info("Run: runner scan")

            await asyncio.sleep(interval)
