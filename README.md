# Emon's Runners

Automated Jira-to-PR workflow CLI. Scans for tickets, creates isolated worktrees, invokes Claude Code in tmux sessions, verifies with lint+tests, and submits draft PRs. Includes a crab tracker to visualize running Claude instances.

![Crab Rave demo](./crab-demo.gif)

## Quick Start

```bash
# Install with uv
uv pip install -e .

# Or install globally as a tool
uv tool install .

# Configure Jira credentials
runner config init

# Browse and select tickets
runner scan

# Work a ticket (launches in tmux)
runner work PAI-123

# Interactive dashboard
runner tui

# Watch your crabs
runner crab
```

## Requirements

- **Python 3.11+**
- **Linux** (process scanner reads `/proc`)
- **tmux** (recommended — parallel worker sessions)
- **git**, **gh** (GitHub CLI), **pnpm**
- **claude** (Claude Code CLI)

## Commands

| Command | Description |
|---------|-------------|
| `runner scan` | Fetch and display Jira tickets |
| `runner work <ID>` | Full lifecycle: ticket to PR |
| `runner work-all` | Batch process multiple tickets in parallel |
| `runner status` | Show in-progress work, queue, and sessions |
| `runner sessions` | List/kill tmux runner sessions |
| `runner tui` | Interactive terminal dashboard |
| `runner crab` | Animated crab tracker |
| `runner config` | Manage configuration (init, set, get, list) |
| `runner daemon` | Periodic ticket scanning |
| `runner run-queue` | Process queued tickets |
| `runner cleanup` | Remove stale worktrees |
| `runner activate <key>` | Activate a license key |
| `runner version` | Show version |

### `runner scan`

Fetch tickets from Jira and display or select interactively.

```bash
runner scan                          # Default: unassigned open tickets
runner scan --status "In Progress"   # Filter by status
runner scan --priority High          # Filter by priority
runner scan --limit 10               # Limit results
runner scan --json                   # JSON output
runner scan --jql "project = PAI AND status = 'To Do'"
```

### `runner work <JIRA-ID>`

Full 10-step lifecycle — auto-launches in a tmux session:

1. Fetch ticket details from Jira
2. Create git worktree with auto-calculated port offsets
3. Copy `.env.local` files with adjusted ports
4. Run `pnpm install`
5. Transition ticket to "In Progress"
6. Invoke Claude Code with ticket context
7. Run verification (lint + tests)
8. Retry with error context if verification fails (up to 2 retries)
9. Commit, push, create draft PR
10. Transition ticket to "In Review", add PR link comment, cleanup worktree

```bash
runner work PAI-123                  # Full lifecycle
runner work PAI-123 --skip-verify   # Skip lint+test
runner work PAI-123 --skip-pr       # Don't create PR
runner work PAI-123 --skip-cleanup  # Keep worktree
runner work PAI-123 --resume        # Resume from last checkpoint
runner work PAI-123 --max-turns 30  # Limit Claude turns
runner work PAI-123 --model sonnet  # Use specific model
runner work PAI-123 --base-branch main
```

### `runner work-all`

Fetch unassigned tickets and launch parallel tmux sessions.

```bash
runner work-all                      # All open tickets
runner work-all --limit 5            # Cap at 5
runner work-all -y                   # Skip confirmation
```

### `runner tui`

Interactive terminal dashboard (plain Rich text, no GUI). Menu-driven:
- **Work on tickets** — enter a ticket ID or scan/browse from Jira
- **View tasks** — active work, tmux sessions, queue status
- **Crab rave** — launches the crab tracker
- **Settings** — view and edit configuration

### `runner crab`

Curses-based animated crab tracker. Detects Claude processes via `/proc` and shows one crab per instance. Active crabs (>5% CPU) scuttle around, idle ones sleep with a flat shell. Each crab shows its PID, CPU%, git branch, and working directory. Press `q` to quit.

There's also a **standalone version** at `crab-tracker.py` — single file, zero dependencies, runs with `python3 crab-tracker.py`.

### `runner status`

Show all in-progress work, queue status, and active tmux sessions.

### `runner sessions`

```bash
runner sessions                      # List all runner sessions
runner sessions kill PAI-123         # Kill a specific session
runner sessions kill-all             # Kill all runner sessions
```

### `runner config`

```bash
runner config init                   # Interactive setup wizard
runner config set jira.project_key PAI
runner config get claude.model
runner config list                   # Show all settings
```

### `runner daemon`

Periodic ticket scanning.

```bash
runner daemon                        # Default: hourly, notify mode
runner daemon --interval 1800        # Every 30 minutes
runner daemon --mode auto-queue      # Queue new tickets automatically
```

### `runner run-queue`

```bash
runner run-queue                     # Process queue sequentially
runner run-queue --parallel 2        # Concurrent processing
```

### `runner cleanup`

Remove stale worktrees and state files interactively.

## Configuration

Config stored at `~/.emons-runners/`:

| File | Purpose |
|------|---------|
| `config` | General settings (key=value) |
| `secrets` | API tokens (mode 0600) |
| `state/` | Per-ticket JSON state tracking |
| `queue.json` | Ticket work queue |
| `seen_tickets.json` | Daemon seen-ticket tracking |
| `plugins/` | Plugin scripts |
| `license.key` | License activation |

**Migration:** On first run, config auto-migrates from `~/.devops-agent/` if it exists.

**Precedence:** Environment variables > secrets > config file > defaults

### Environment Variables

Any config key maps to `RUNNER_` prefix with dots replaced by `_`:

```bash
export RUNNER_JIRA_BASE_URL="https://myorg.atlassian.net"
export RUNNER_JIRA_API_TOKEN="your-token"
export RUNNER_CLAUDE_MODEL="sonnet"
```

### Settings Reference

| Key | Default | Description |
|-----|---------|-------------|
| `jira.base_url` | (required) | Jira instance URL |
| `jira.email` | (required) | Auth email |
| `jira.api_token` | (required) | API token (stored in secrets) |
| `jira.project_key` | `PAI` | Default project key |
| `git.base_branch` | `dev` | Branch to fork worktrees from |
| `claude.model` | `opus` | Claude model |
| `claude.max_turns` | `50` | Max agent turns |
| `pr.base_branch` | `dev` | PR target branch |
| `pr.draft` | `true` | Create as draft PR |
| `daemon.interval` | `3600` | Scan interval (seconds) |
| `daemon.mode` | `notify` | notify / auto-queue / interactive |

## Architecture

Python package built with Typer (CLI), Rich (terminal output), httpx (async HTTP), and libtmux (session management).

```
src/emons_runners/
├── cli.py                 # Typer CLI entry point (all commands)
├── interactive.py         # Plain terminal interactive dashboard (Rich)
├── crab_curses.py         # Curses-based crab tracker
├── core/
│   ├── config.py          # ConfigManager — env/secrets/config loading, validation
│   ├── state.py           # StateManager — per-ticket JSON state + queue + seen-tickets
│   ├── runner.py          # AsyncRunner — subprocess management with streaming callbacks
│   ├── log.py             # Rich-based structured logging (log_info, log_success, etc.)
│   └── types.py           # Enums, dataclasses, CrabEntity, ProcessScanner
├── modules/
│   ├── jira.py            # JiraClient — async Jira REST API (httpx, Basic Auth)
│   ├── git.py             # GitOperations — worktree create/remove, commit, push, port offsets
│   ├── claude.py          # ClaudeInvoker — `claude -p` invocation with prompt building
│   ├── verify.py          # Verifier — pnpm lint + test runner
│   ├── pr.py              # PRCreator — `gh pr create` wrapper
│   ├── tmux.py            # TmuxManager — libtmux session create/kill/list
│   └── plugins.py         # PluginManager — dynamic hook loading from ~/.emons-runners/plugins/
├── workflows/
│   ├── work.py            # WorkPipeline — the 10-step ticket lifecycle, resumable
│   ├── scan.py            # ScanWorkflow — ticket fetching with JQL + filters
│   ├── work_all.py        # WorkAllWorkflow — parallel batch via tmux
│   ├── daemon.py          # DaemonWorkflow — periodic Jira scanning loop
│   └── queue.py           # QueueWorkflow — sequential/parallel queue processing
└── licensing/
    ├── verify.py          # LicenseManager — RSA signature verification
    ├── exceptions.py      # LicenseError, LicenseExpiredError
    └── public_key.pem     # Embedded public key (when shipping commercially)
```

### Key Design Decisions

- **Plain terminal over TUI framework** — `interactive.py` uses Rich for formatting/prompts. Crab tracker uses stdlib curses. No Textual or other TUI dependency.
- **Every command works headless** — CLI commands don't require the interactive dashboard. Works in CI/scripts.
- **Tmux-first** — `runner work` auto-wraps itself in a tmux session so workers run detached.
- **Resumable state** — work state persisted to JSON after each stage. `--resume` picks up where it left off.
- **Config layering** — env vars > secrets file (0600 perms) > config file > defaults.
- **Modules are composable** — every module can be imported independently for custom workflows.

### Process Detection (Crab Tracker)

`ProcessScanner` in `core/types.py` reads `/proc` to find Claude processes:

| Type | Detection |
|------|-----------|
| `CLI` | `/proc/{pid}/cmdline` matches `claude` binary |
| `VS` | cmdline contains `.vscode-server/extensions/anthropic.claude-code` |
| `RUNNER` | Claude whose parent tree (up to 5 levels) contains `runner work` or `tmux`, or cwd has `.runner-marker` |

CPU is measured delta-style from `/proc/{pid}/stat` utime+stime between scan intervals. Branch is read by walking up from cwd to find `.git/HEAD`.

### Crab ASCII Art

Awake (raised shell, 4 walk frames with alternating legs):
```
 ▐▛███▜▌
▝▜█████▛▘
  ▘▘ ▝▝
```

Asleep (flat shell, 2 frames with floating z-bubbles):
```
      z
     Z
 ▐█████▌
▝▜█████▛▘
  ▘▘ ▝▝
```

## Plugins

Drop `.py` files in `~/.emons-runners/plugins/`. Each defines `register(plugin_manager)` and hooks into lifecycle points:

| Hook | When |
|------|------|
| `post_analyze` | After fetching ticket details |
| `pre_implement` | Before Claude invocation |
| `post_implement` | After implementation |
| `pre_pr` | Before PR creation |

## Licensing

Optional RSA-based license system. When `licensing/public_key.pem` exists, license is checked at startup. Without it (dev mode), everything runs freely.

```bash
# Activate
runner activate <base64-license-key>

# Key generation (not shipped — run locally with private key)
python scripts/generate_license.py --name "Customer" --email "x@y.com"
```

License format: base64-encoded JSON payload + RSA-SHA256 signature. Tamper-proof without the private key.

## Custom Workflows

Every module is importable for scripting:

```python
#!/usr/bin/env python3
import anyio
from emons_runners.core.config import ConfigManager
from emons_runners.modules.jira import JiraClient
from emons_runners.modules.tmux import TmuxManager

async def main():
    cfg = ConfigManager().load()
    jira = JiraClient(cfg.jira_base_url, cfg.jira_email, cfg.jira_api_token.get_secret_value())
    tmux = TmuxManager()

    tickets = await jira.search("project = PAI AND status = 'Open'", limit=3)
    for t in tickets:
        tmux.create_session(t.key, f"runner work {t.key} --skip-pr")
        print(f"Launched: runner-{t.key}")
    await jira.close()

anyio.run(main)
```

## Development

```bash
# Clone and install in dev mode
git clone <repo-url>
cd emons-runners
uv venv && uv pip install -e .

# Run
uv run runner version
uv run runner --help

# Standalone crab tracker (no install needed)
python3 crab-tracker.py
```

### Dependencies

| Package | Purpose |
|---------|---------|
| typer | CLI framework |
| rich | Terminal formatting, tables, prompts |
| httpx | Async HTTP client (Jira API) |
| pydantic | Config validation, typed models |
| libtmux | Programmatic tmux control |
| anyio | Async primitives |
| cryptography | RSA license verification |
| filelock | Parallel worktree locking |

### Resumability

Work state tracked in `~/.emons-runners/state/<JIRA-ID>.json` with stage enum:

```
INITIALIZED → DEPS_INSTALLED → IN_PROGRESS → IMPLEMENTING → IMPLEMENTED
→ VERIFYING → VERIFIED → COMMITTED → PR_CREATED
```

Failed runs can be resumed: `runner work PAI-123 --resume`

### Debug Mode

```bash
export RUNNER_DEBUG=1
runner scan
```
