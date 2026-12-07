"""Обработка служебных команд терминального чата."""

from .ui import console


def handle_command(raw_text: str, session) -> tuple[bool, bool]:
    """Возвращает (команда_обработана, нужно_выйти)."""
    cmd = raw_text.strip()
    if not cmd.startswith("/"):
        return False, False

    parts = cmd.split(maxsplit=1)
    name = parts[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else ""

    if name == "/exit":
        return True, True

    if name == "/new":
        session.reset()
        console.print(f"[green]Новый диалог начат.[/green] source_uuid: [dim]{session.source_uuid}[/dim]")
        return True, False

    if name == "/history":
        if not session.history:
            console.print("[dim]История пуста.[/dim]")
            return True, False
        for role, text in session.history:
            console.print(f"[bold]{role}:[/bold] {text}")
        return True, False

    if name == "/model":
        if not arg:
            console.print(f"Текущая модель: [green]{session.model_name}[/green]")
            return True, False
        session.model_name = arg
        console.print(f"Модель переключена на: [green]{session.model_name}[/green]")
        return True, False

    console.print(f"[yellow]Неизвестная команда:[/yellow] {name}")
    return True, False
