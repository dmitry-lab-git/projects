"""Append-only SQL task tracker integration for CTO Workspace."""

from __future__ import annotations

from db_connection import get_cursor


def get_next_tasks(limit: int = 5) -> list[dict]:
    """Fetch top unblocked tasks sorted by priority_score."""
    with get_cursor("cto") as cur:
        cur.execute(
            """
            SELECT id, title, status, priority_score, labels, git_branch
            FROM development.v_next_up
            LIMIT %s;
            """,
            (limit,),
        )
        cols = [desc[0] for desc in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]


def get_task_details(task_id: int) -> dict | None:
    """Fetch full details for a single task from v_tasks_current."""
    with get_cursor("cto") as cur:
        cur.execute(
            """
            SELECT id, title, description, status, business_value,
                   urgency, git_branch, labels, due_date
            FROM development.v_tasks_current
            WHERE id = %s;
            """,
            (task_id,),
        )
        row = cur.fetchone()
        if not row:
            return None
        cols = [desc[0] for desc in cur.description]
        return dict(zip(cols, row))


def add_task(title: str, description: str | None = None) -> dict:
    """Create a new task via append-only SQL function."""
    with get_cursor("cto") as cur:
        cur.execute(
            "SELECT * FROM development.add_task(%s, %s);",
            (title, description),
        )
        row = cur.fetchone()
        if not row:
            return {}
        cols = [desc[0] for desc in cur.description]
        return dict(zip(cols, row))


def start_task(
    task_id: int, branch: str | None = None, comment: str | None = None
) -> dict:
    """Log transition of a task into 'in_progress'."""
    with get_cursor("cto") as cur:
        cur.execute(
            "SELECT * FROM development.start_task(%s, %s, %s);",
            (task_id, branch, comment),
        )
        row = cur.fetchone()
        if not row:
            return {}
        cols = [desc[0] for desc in cur.description]
        return dict(zip(cols, row))


def complete_task(task_id: int, comment: str | None = None) -> dict:
    """Log transition of a task into 'done'."""
    with get_cursor("cto") as cur:
        cur.execute(
            "SELECT * FROM development.done_task(%s, %s);",
            (task_id, comment),
        )
        row = cur.fetchone()
        if not row:
            return {}
        cols = [desc[0] for desc in cur.description]
        return dict(zip(cols, row))


def format_tasks_table(tasks: list[dict]) -> str:
    """Format task list for CLI output or LLM context injection."""
    if not tasks:
        return "Активных разблокированных задач в очереди нет."

    lines = ["ID | Status      | Score | Title", "-" * 65]
    for t in tasks:
        branch = f" [{t['git_branch']}]" if t.get("git_branch") else ""
        lines.append(
            f"{t['id']:<2} | {t['status']:<11} | {t['priority_score']:<5} | {t['title']}{branch}"
        )
    return "\n".join(lines)
