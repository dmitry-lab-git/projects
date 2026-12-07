"""Цикл работы консольного чата SI Connection."""

from contextlib import nullcontext
import os
from google import genai
from rich.prompt import Prompt

from db_connection import get_conn
from db_connection.vault_loader import get_secrets_for_project
from si_connection.session import SISession
from .commands import handle_command
from .ui import console, show_banner, show_reply

VAULT_PROFILE = "cto"



def run_chat(
    client=None,
    conn=None,
    model_name: str = "gemini-3.1-flash-lite",
    target_name: str = "technical",
    vault_profile: str = VAULT_PROFILE,
) -> None:
    if client is None:
        secrets = get_secrets_for_project(vault_profile)
        api_key = (
            secrets.get("GEMINI_API_KEY")
            or os.getenv("GEMINI_API_KEY")
            or os.getenv("GOOGLE_API_KEY")
        )
        if not api_key:
            console.print(
                f"[bold red]Не найден GEMINI_API_KEY в Vault ('{vault_profile}') или окружении.[/bold red]"
            )
            return
        client = genai.Client(api_key=api_key)

    conn_ctx = get_conn(vault_profile) if conn is None else nullcontext(conn)

    with conn_ctx as active_conn:
        session = SISession(
            client=client,
            conn=active_conn,
            model_name=model_name,
            target_name=target_name,
        )
        show_banner(session)

        while True:
            try:
                user_text = Prompt.ask("\n[bold green]Вы[/bold green]").strip()
            except (KeyboardInterrupt, EOFError):
                break

            if not user_text:
                continue

            handled, should_exit = handle_command(user_text, session)
            if should_exit:
                break
            if handled:
                continue

            try:
                reply = session.send(user_text)
                if reply:
                    show_reply(reply)
                else:
                    console.print("[yellow]Пустой ответ от secure_api_call.[/yellow]")
            except Exception as exc:
                # При ошибке в транзакции возвращаем соединение в чистое состояние
                if not getattr(active_conn, "closed", False):
                    active_conn.rollback()
                console.print(f"[bold red]Ошибка:[/bold red] {exc}")
