"""Оформление вывода чата в терминале."""

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel

console = Console()


def show_banner(session) -> None:
    console.print(
        Panel.fit(
            f"[bold cyan]SI Connection CLI[/bold cyan]\n"
            f"Модель: [green]{session.model_name}[/green] | "
            f"Сессия: [dim]{session.source_uuid}[/dim]\n"
            f"Команды: [yellow]/new[/yellow], [yellow]/history[/yellow], "
            f"[yellow]/model <имя>[/yellow], [yellow]/exit[/yellow]",
            border_style="cyan",
        )
    )


def show_reply(text: str) -> None:
    console.print("\n[bold blue]Ассистент[/bold blue]")
    console.print(Markdown(text))
