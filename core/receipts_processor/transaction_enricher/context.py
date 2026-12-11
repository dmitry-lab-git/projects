import json
import re
from typing import Any


def fetch_all_rows(conn, sql: str) -> list[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute(sql)
        cols = [desc[0] for desc in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]


def load_dictionaries_context(conn) -> dict[str, Any]:
    """Загружает активные справочники и шаблоны с match_rule."""
    entities = fetch_all_rows(
        conn,
        """
        SELECT e.id::text, e.entity_id AS code, e.entity_name AS name,
               e.category_id AS default_category_code
        FROM dicts.entities e
        JOIN dicts.dict_statuses s ON e.status_id = s.id
        WHERE s.code = 'ACTIVE'
        ORDER BY e.code
        """,
    )
    categories = fetch_all_rows(
        conn,
        """
        SELECT c.id::text, c.category_id AS code, c.category_name AS name,
               c.parent_category_id
        FROM dicts.dict_categories c
        JOIN dicts.dict_statuses s ON c.status_id = s.id
        WHERE s.code = 'ACTIVE'
        ORDER BY c.code
        """,
    )
    contragents = fetch_all_rows(
        conn,
        """
        SELECT ca.id::text, ca.contragent_id AS code, ca.contragent_name AS name,
               ca.contragent_type AS type, ca.description, le.tax_number AS bin_iin
        FROM dicts.contragents ca
        JOIN dicts.dict_statuses s ON ca.status_id = s.id
        LEFT JOIN dicts.legal_entities le ON ca.legal_entity_id = le.id
        WHERE s.code = 'ACTIVE'
        ORDER BY ca.code
        """,
    )
    accounts = fetch_all_rows(
        conn,
        """
        SELECT a.id::text, a.account_id AS code, a.account_name AS name,
               a.entity_id AS entity_code, a.account_identifier,
               a.keywords, cur.currency_id AS currency
        FROM dicts.accounts a
        JOIN dicts.dict_statuses s ON a.status_id = s.id
        LEFT JOIN dicts.dicts_currencies cur ON a.currency = cur.id
        WHERE s.code = 'ACTIVE'
        ORDER BY a.code
        """,
    )
    responsibles = fetch_all_rows(
        conn,
        """
        SELECT r.id::text, r.responsible_id AS code, r.resp_name AS name
        FROM dicts.responsibles r
        JOIN dicts.dict_statuses s ON r.status_id = s.id
        WHERE s.code = 'ACTIVE'
        ORDER BY r.code
        """,
    )
    types = fetch_all_rows(
        conn,
        """
        SELECT t.id::text, t.type_id AS code, t.type_name AS name,
               t.net_value_effect, t.needs_entity
        FROM dicts.dict_types t
        JOIN dicts.dict_statuses s ON t.status_id = s.id
        WHERE s.code = 'ACTIVE'
        ORDER BY t.code
        """,
    )
    templates = fetch_all_rows(
        conn,
        """
        SELECT t.id::text, t.transaction_name, t.account_id::text,
               t.type_id::text, t.entity_id::text, t.category_id::text,
               t.responsible_id::text, t.contragent_from_id::text,
               t.contragent_to_id::text, t.match_rule
        FROM processing.transaction_templates t
        JOIN dicts.dict_statuses s ON t.status_id = s.id
        WHERE s.code = 'ACTIVE' AND t.match_rule IS NOT NULL
        ORDER BY t.created_at ASC, t.id ASC
        """,
    )
    return {
        "entities": entities,
        "categories": categories,
        "contragents": contragents,
        "accounts": accounts,
        "responsibles": responsibles,
        "transaction_types": types,
        "templates": templates,
    }


def normalize_identifier(val: str | None) -> str:
    if not val:
        return ""
    return re.sub(r"[^0-9A-Za-z]", "", val).upper()


def match_account_by_identifier(
    receipt_payload: Any,
    accounts: list[dict[str, Any]],
) -> str | None:
    if not receipt_payload:
        return None
    raw = receipt_payload if isinstance(receipt_payload, str) else json.dumps(receipt_payload, ensure_ascii=False)
    compact = normalize_identifier(raw)
    if not compact:
        return None
    matches = [
        acc["id"].lower()
        for acc in accounts
        if len(ident := normalize_identifier(acc.get("account_identifier"))) >= 8 and ident in compact
    ]
    return matches[0] if len(matches) == 1 else None


def get_account_templates(matched_account_id: str | None, templates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not matched_account_id:
        return []
    return [
        {
            "template_name": tpl["transaction_name"],
            "match_rule": tpl.get("match_rule"),
            "fields": {
                k: tpl.get(k)
                for k in ("entity_id", "category_id", "responsible_id", "contragent_from_id", "contragent_to_id", "type_id")
            },
        }
        for tpl in templates
        if (tpl.get("account_id") or "").lower() == matched_account_id
    ]


def format_dictionaries_compact(ctx: dict[str, Any]) -> str:
    lines = ["### ENTITIES (id | code | name | default_cat)"]
    lines += [f"{r['id']}|{r['code']}|{r['name']}|{r.get('default_category_code') or ''}" for r in ctx["entities"]]
    lines += ["", "### CATEGORIES (id | code | name)"]
    lines += [f"{r['id']}|{r['code']}|{r['name']}" for r in ctx["categories"]]
    lines += ["", "### CONTRAGENTS (id | code | name | bin_iin | desc)"]
    lines += [
        f"{r['id']}|{r['code']}|{r['name']}|{r.get('bin_iin') or ''}|{(r.get('description') or '').replace(chr(10), ' ')[:60]}"
        for r in ctx["contragents"]
    ]
    lines += ["", "### ACCOUNTS (id | code | name | entity | identifier | currency | keywords)"]
    lines += [
        f"{r['id']}|{r['code']}|{r['name']}|{r.get('entity_code') or ''}|{r.get('account_identifier') or ''}|{r.get('currency') or ''}|{(r.get('keywords') or '').replace(chr(10), ' ')}"
        for r in ctx["accounts"]
    ]
    lines += ["", "### RESPONSIBLES (id | code | name)"]
    lines += [f"{r['id']}|{r['code']}|{r['name']}" for r in ctx["responsibles"]]
    lines += ["", "### TRANSACTION_TYPES (id | code | name | net_effect | needs_entity)"]
    lines += [f"{r['id']}|{r['code']}|{r['name']}|{r.get('net_value_effect') or ''}|{r.get('needs_entity')}" for r in ctx["transaction_types"]]
    return "\n".join(lines)
