"""Output formatters for CLI commands."""

from __future__ import annotations

import json
import sys
from typing import Any

from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.text import Text


def _configure_standard_streams() -> None:
    """Prefer predictable UTF-8 CLI output and replace unsupported characters."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if not callable(reconfigure):
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            # Some embedded or already-closed streams cannot be reconfigured.
            # Keep the stream usable; Rich will report any remaining I/O error.
            continue


_configure_standard_streams()
console = Console()


def print_success(message: str) -> None:
    """Print a success message."""
    console.print(f"[green][+][/green] {message}")


def print_error(message: str) -> None:
    """Print an error message."""
    console.print(f"[red][x][/red] {message}")


def print_warning(message: str) -> None:
    """Print a warning message."""
    console.print(f"[yellow][!][/yellow] {message}")


def print_info(message: str) -> None:
    """Print an info message."""
    console.print(f"[blue][i][/blue] {message}")


def print_table(
    headers: list[str],
    rows: list[list[str]],
    title: str | None = None,
) -> None:
    """Print a formatted table."""
    table = Table(title=title, show_header=True, header_style="bold cyan")
    for header in headers:
        table.add_column(header)
    for row in rows:
        table.add_row(*row)
    console.print(table)


def print_key_value_pairs(data: dict[str, Any], title: str | None = None) -> None:
    """Print key-value pairs in a formatted way."""
    if title:
        console.print(f"[bold]{title}[/bold]")
    for key, value in data.items():
        if value is None:
            value_str = "[dim]None[/dim]"
        elif isinstance(value, bool):
            value_str = "[green]true[/green]" if value else "[red]false[/red]"
        elif isinstance(value, (dict, list)):
            value_str = json.dumps(value, indent=2)
        else:
            value_str = str(value)
        console.print(f"  [cyan]{key}:[/cyan] {value_str}")


def print_json(data: Any) -> None:
    """Print JSON with syntax highlighting."""
    console.print_json(json.dumps(data, default=str))


def confirm(prompt: str, default: bool = False) -> bool:
    """Prompt for confirmation."""
    suffix = " [Y/n]" if default else " [y/N]"
    response = console.input(f"{prompt}{suffix}: ").strip().lower()
    if not response:
        return default
    return response in ("y", "yes")


def print_panel(content: str, title: str | None = None, style: str = "blue") -> None:
    """Print content in a panel."""
    console.print(Panel(content, title=title, border_style=style))
