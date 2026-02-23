"""Rich-based structured logging."""

from __future__ import annotations

from rich.console import Console

_console = Console(stderr=True)


def get_console() -> Console:
    """Return the shared Rich console (writes to stderr)."""
    return _console


def log_info(message: str) -> None:
    _console.print(f"[blue]\\[INFO][/blue] {message}")


def log_success(message: str) -> None:
    _console.print(f"[green]\\[OK][/green] {message}")


def log_warn(message: str) -> None:
    _console.print(f"[yellow]\\[WARN][/yellow] {message}")


def log_error(message: str) -> None:
    _console.print(f"[red]\\[ERROR][/red] {message}")


def log_debug(message: str) -> None:
    import os
    if os.environ.get("RUNNER_DEBUG") == "1":
        _console.print(f"[dim]\\[DEBUG][/dim] {message}")


def log_step(step: str, message: str) -> None:
    _console.print(f"[cyan]\\[{step}][/cyan] {message}")


def log_header(title: str) -> None:
    _console.print(f"\n[bold white]{title}[/bold white]")
    _console.print(f"[dim]{'─' * len(title)}[/dim]")
