"""Безопасный Read-Only SQL-инспектор БД ledger для агента."""
from __future__ import annotations

import json
import sys
from db_connection import get_conn

FORBIDDEN_KEYWORDS = (
    "INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "TRUNCATE",
    "CREATE", "GRANT", "REVOKE", "COPY", "VACUUM", "EXECUTE",
)

def run_readonly_query(sql: str, profile: str = "tech_auditor", limit: int = 80) -> list[dict]:
    cleaned = sql.strip().rstrip(";")
    if not cleaned:
        raise ValueError("Пустой SQL-запрос.")
    if ";" in cleaned:
        raise ValueError("Множественные SQL-запросы через ';' запрещены.")

    upper = cleaned.upper()
    if not (upper.startswith("SELECT") or upper.startswith("WITH")):
        raise PermissionError("Разрешены только запросы SELECT или WITH.")
    for kw in FORBIDDEN_KEYWORDS:
        if f" {kw} " in f" {upper} ":
            raise PermissionError(f"Запрещённое ключевое слово в read-only режиме: {kw}")

    with get_conn(profile) as conn:
        conn.read_only = True
        try:
            with conn.cursor() as cur:
                cur.execute("SET LOCAL statement_timeout = '10s';")
                cur.execute(cleaned)
                if not cur.description:
                    return []
                cols = [d[0] for d in cur.description]
                rows = cur.fetchmany(limit)
                return [dict(zip(cols, r)) for r in rows]
        finally:
            conn.rollback()
            conn.read_only = False

if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit('Использование: python -m workspace_module.db_inspector "SELECT ..."')
    data = run_readonly_query(sys.argv[1])
    out = json.dumps(data, ensure_ascii=False, default=str, indent=1)
    print(out[:6000] + ("\n...(обрезано, уточни WHERE/LIMIT)" if len(out) > 6000 else ""))
