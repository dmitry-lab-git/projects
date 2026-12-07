"""Цикл работы консольного чата SI Connection."""

import os
from dotenv import load_dotenv
from google import genai
from rich.prompt import Prompt
from core.db_utils.db_access import get_db_connection
from si_connection.session import SISession
from .commands import handle_command
from .ui import console, show_banner, show_reply

ENV_PATH = "/home/fujitsu-u745/Projects/secure_folder/api_manager/.env"


def run_chat(
    client=None,
    conn=None,
    model_name: str = "gemini-3.1-flash-lite",
    target_name: str = "technical",
) -> None:
    load_dotenv(ENV_PATH)

    if client is None:
        api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        if not api_key:
            console.print("[bold red]Не найден GEMINI_API_KEY / GOOGLE_API_KEY в окружении.[/bold red]")
            return
        client = genai.Client(api_key=api_key)

    own_conn = False
    if conn is None:
        conn = get_db_connection()
        own_conn = True

    session = SISession(
        client=client,
        conn=conn,
        model_name=model_name,
        target_name=target_name,
    )
    show_banner(session)

    try:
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
                console.print(f"[bold red]Ошибка:[/bold red] {exc}")
    finally:
        if own_conn and conn and not getattr(conn, "closed", False):
            conn.close()
