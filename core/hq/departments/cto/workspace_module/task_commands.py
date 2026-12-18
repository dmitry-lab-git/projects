"""Slash-command handlers for SQL task manager inside CTO CLI."""

from __future__ import annotations

from workspace_module.task_tracker import (
    add_task,
    complete_task,
    format_tasks_table,
    get_next_tasks,
    get_task_details,
    start_task,
)

TASK_COMMANDS = {"/tasks", "/task", "/start", "/done", "/add_task"}


def handle_task_command(raw_input: str) -> str | None:
    """Process task-related slash commands. Returns None if not a task command."""
    text = raw_input.strip()
    if not text.startswith("/"):
        return None

    parts = text.split(maxsplit=1)
    cmd = parts[0].lower()
    if cmd not in TASK_COMMANDS:
        return None

    arg_str = parts[1].strip() if len(parts) > 1 else ""

    try:
        if cmd == "/tasks":
            limit = int(arg_str) if arg_str.isdigit() else 5
            return format_tasks_table(get_next_tasks(limit))

        if cmd == "/task":
            if not arg_str.isdigit():
                return "Использование: /task <id>"
            details = get_task_details(int(arg_str))
            if not details:
                return f"Задача #{arg_str} не найдена."
            return (
                f"[{details['id']}] {details['title']} ({details['status']})\n"
                f"Приоритет: value={details['business_value']}, urgency={details['urgency']}\n"
                f"Ветка: {details['git_branch'] or '-'}\n"
                f"Описание: {details['description'] or '-'}"
            )

        if cmd == "/start":
            sub = arg_str.split(maxsplit=1)
            if not sub or not sub[0].isdigit():
                return "Использование: /start <id> [git_branch]"
            task_id = int(sub[0])
            branch = sub[1].strip() if len(sub) > 1 else None
            res = start_task(task_id, branch=branch, comment="Started via CTO CLI")
            return f"Задача #{task_id} -> in_progress (event_id={res.get('event_id')})."

        if cmd == "/done":
            sub = arg_str.split(maxsplit=1)
            if not sub or not sub[0].isdigit():
                return "Использование: /done <id> [comment]"
            task_id = int(sub[0])
            comment = sub[1].strip() if len(sub) > 1 else "Completed via CTO CLI"
            res = complete_task(task_id, comment=comment)
            return f"Задача #{task_id} -> done (event_id={res.get('event_id')})."

        if cmd == "/add_task":
            if not arg_str:
                return "Использование: /add_task <PREFIX-000: Title> | [Description]"
            t_parts = [p.strip() for p in arg_str.split("|", 1)]
            res = add_task(t_parts[0], t_parts[1] if len(t_parts) > 1 else None)
            return (
                f"Создана задача #{res.get('id')}: {res.get('title')} "
                f"(score={res.get('priority_score')})."
            )
    except Exception as exc:
        return f"Ошибка SQL Task Manager: {exc}"

    return None
