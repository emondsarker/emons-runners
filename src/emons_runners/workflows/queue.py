"""Queue processing — sequential or parallel."""

from __future__ import annotations

from emons_runners.core.config import ConfigManager
from emons_runners.core.log import log_error, log_header, log_info, log_success
from emons_runners.core.state import StateManager
from emons_runners.core.types import QueueStatus
from emons_runners.modules.tmux import TmuxManager


class QueueWorkflow:
    """Process queued tickets."""

    def __init__(
        self,
        config: ConfigManager,
        state: StateManager,
        tmux: TmuxManager,
    ) -> None:
        self.config = config
        self.state = state
        self.tmux = tmux

    def process(self, parallel: int = 1) -> int:
        """Process the queue. Returns number of tickets processed."""
        log_header("Processing Queue")

        # Snapshot all pending items
        pending: list[str] = []
        while True:
            next_id = self.state.queue_next()
            if next_id is None:
                break
            self.state.queue_mark(next_id, QueueStatus.PROCESSING)
            pending.append(next_id)

        if not pending:
            log_info("Queue is empty")
            return 0

        log_info(f"Queued: {len(pending)} ticket(s) | Concurrency: {parallel}")

        if parallel <= 1:
            # Sequential — launch each in tmux and wait
            for jira_id in pending:
                log_info(f"Processing: {jira_id}")
                session = self.tmux.session_name(jira_id)
                self.tmux.create_session(session, f"runner work {jira_id} --in-tmux")
                self.state.queue_mark(jira_id, QueueStatus.DONE)

            log_success(f"Launched {len(pending)} ticket(s) from queue")
            return len(pending)
        else:
            # Parallel — launch all as tmux sessions
            for jira_id in pending:
                session = self.tmux.session_name(jira_id)
                self.tmux.create_session(session, f"runner work {jira_id} --in-tmux")

            log_info(f"All {len(pending)} queued tickets launched in tmux sessions.")
            return len(pending)
