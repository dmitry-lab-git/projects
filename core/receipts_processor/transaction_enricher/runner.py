import json
import logging
from pathlib import Path
import re
from typing import Any

from api_manager.service import secure_api_call
from core.db_utils.db_access import db_execute, db_fetch_row
from receipts_processor.status_manager import StatusRegistry
from receipts_processor.transaction_enricher.context import (
    format_dictionaries_compact,
    get_account_templates,
    load_dictionaries_context,
    match_account_by_identifier,
)

MAX_ENRICH_ITERATIONS = 200
ENRICHMENT_DIR = Path(__file__).resolve().parent.parent / "promts" / "enrichment"
ENRICHMENT_PROMPT_PATH = ENRICHMENT_DIR / "base.txt"

REQUIRED_STAGING_FIELDS = [
    "entity_id",
    "category_id",
    "responsible_id",
    "contragent_from_id",
    "contragent_to_id",
    "account_id",
    "type_id",
    "currency_id",
    "amount",
    "operation_date",
]


def _format_statement_cases(cases_path: Path) -> str:
    if not cases_path.exists():
        return ""
    data = json.loads(cases_path.read_text(encoding="utf-8"))
    blocks: list[str] = []
    for case in data.get("cases", []):
        if not case.get("enabled", True):
            continue
        idents = ", ".join(case.get("match", {}).get("account_identifiers", []))
        rules = "\n".join(f"- {rule}" for rule in case.get("prompt_rules", []))
        header = f"КЕЙС ВЫПИСКИ `{case['id']}`" + (f" (идентификаторы: {idents})" if idents else "")
        blocks.append(f"{header}:\n{rules}")
    return "\n\n".join(blocks)


def load_enrichment_prompt_template() -> str:
    core_dir = ENRICHMENT_DIR / "core"
    if not core_dir.exists():
        return ENRICHMENT_PROMPT_PATH.read_text(encoding="utf-8")

    parts = [
        (core_dir / "01_role_and_guardrails.txt").read_text(encoding="utf-8").strip(),
        (ENRICHMENT_DIR / "profiles" / "receipt.txt").read_text(encoding="utf-8").strip(),
        (ENRICHMENT_DIR / "profiles" / "statement.txt").read_text(encoding="utf-8").strip(),
    ]
    cases_text = _format_statement_cases(ENRICHMENT_DIR / "statement_cases.json")
    if cases_text:
        parts.append(cases_text)
    parts.extend([
        (core_dir / "02_context_blocks.txt").read_text(encoding="utf-8").strip(),
        (core_dir / "03_output_schema.txt").read_text(encoding="utf-8").strip(),
    ])
    return "\n\n".join(parts)


def _parse_llm_json(raw_text: str | None) -> dict[str, Any] | None:
    if not raw_text:
        return None
    try:
        match = re.search(r"\{.*\}", raw_text, re.DOTALL)
        return json.loads(match.group(0)) if match else None
    except Exception as exc:
        logging.error(f"transaction_enricher: Ошибка парсинга JSON от LLM: {exc}")
        return None


def _sanitize_uuid(val: Any, valid_uuids: set[str]) -> str | None:
    if not val or not isinstance(val, str):
        return None
    cleaned = val.strip().lower()
    return cleaned if cleaned in valid_uuids else None


def _normalize_tx_name(raw_name: str | None, max_len: int = 250) -> str | None:
    if not raw_name:
        return None
    cleaned = " ".join(raw_name.strip().split())
    if len(cleaned) <= max_len:
        return cleaned
    parts = [p.strip() for p in cleaned.split(",") if p.strip()]
    if len(parts) <= 1:
        return cleaned[: max_len - 1].rstrip() + "…"
    acc: list[str] = []
    for idx, part in enumerate(parts):
        suffix = f", … (+{len(parts) - idx} поз.)"
        if len(", ".join(acc + [part])) + len(suffix) > max_len and acc:
            return ", ".join(acc) + suffix
        acc.append(part)
    return ", ".join(acc)[:max_len]


def _build_receipt_context(
    row: dict[str, Any],
    pre_staging_id: str,
    matched_account_id: str | None,
    templates: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "pre_staging_id": pre_staging_id,
        "operation_date": str(row["operation_date"]) if row.get("operation_date") else None,
        "operation_time": str(row["operation_time"]) if row.get("operation_time") else None,
        "amount": float(row["amount"]) if row.get("amount") is not None else None,
        "currency_code": row.get("currency_code"),
        "already_matched_contragent_to_id": str(row["contragent_to_id"]) if row.get("contragent_to_id") else None,
        "document_kind": row.get("receipt_document_kind") or "other",
        "evidence_level": row.get("receipt_evidence_level") or "INFORMATIVE",
        "receipt_legal_name": row.get("receipt_legal_name"),
        "receipt_tax_number": row.get("receipt_tax_number"),
        "matched_account_id": matched_account_id,
        "account_templates": get_account_templates(matched_account_id, templates),
        "raw_notes": row.get("raw_notes"),
        "receipt_payload": row.get("receipt_payload"),
    }


def run_enrichment_pipeline(client, conn) -> None:
    """Обогащает записи pre_staging_transactions в статусе IMPORTED через LLM."""
    prompt_template = load_enrichment_prompt_template()
    registry = StatusRegistry(conn)
    st_review = registry.get("TRANSACTION", "NEED_REVIEW")
    st_reviewed = registry.get("TRANSACTION", "REVIEWED")
    st_posted = registry.get("TRANSACTION", "POSTED")
    st_error = registry.get("TRANSACTION", "IMPORT_ERROR")

    dicts_context = load_dictionaries_context(conn)
    dictionaries_json = format_dictionaries_compact(dicts_context)
    valid_uuids = {
        item["id"].lower()
        for key, items in dicts_context.items()
        if key != "templates"
        for item in items
        if item.get("id")
    }

    seen_ids: set[str] = set()
    for iteration in range(1, MAX_ENRICH_ITERATIONS + 1):
        row = db_fetch_row(conn, "GET_NEXT_IMPORTED_PRE_STAGING", ())
        if not row:
            logging.info("Очередь pre_staging (IMPORTED) пуста.")
            break

        pre_staging_id = str(row["id"])
        if pre_staging_id in seen_ids:
            logging.critical(f"АВАРИЙНАЯ ОСТАНОВКА: Запись {pre_staging_id} повторно в выборке!")
            break
        seen_ids.add(pre_staging_id)
        logging.info(f"Обогащение pre_staging [{iteration}/{MAX_ENRICH_ITERATIONS}]: {pre_staging_id}")

        matched_account_id = match_account_by_identifier(row.get("receipt_payload"), dicts_context["accounts"])
        receipt_context = _build_receipt_context(row, pre_staging_id, matched_account_id, dicts_context["templates"])
        prompt = (
            prompt_template
            .replace("{dictionaries_json}", dictionaries_json)
            .replace("{receipt_context_json}", json.dumps(receipt_context, ensure_ascii=False, default=str))
        )

        try:
            raw = secure_api_call(
                client=client, prompt_text=prompt, conn=conn, source_uuid=pre_staging_id, target_name="receipts"
            )
            parsed = _parse_llm_json(raw)
            if not parsed or "resolved_fields" not in parsed:
                with conn.transaction():
                    db_execute(conn, "UPDATE_PRE_STAGING_STATUS", (st_error, pre_staging_id))
                continue

            rf = parsed.get("resolved_fields") or {}
            suggestions = parsed.get("ai_suggestions") or {}
            notes_summary = parsed.get("extracted_notes_summary") or row.get("raw_notes")
            resolved = {
                "entity_id": _sanitize_uuid(rf.get("entity_id"), valid_uuids),
                "category_id": _sanitize_uuid(rf.get("category_id"), valid_uuids),
                "responsible_id": _sanitize_uuid(rf.get("responsible_id"), valid_uuids)
                or (str(row["responsible_id"]) if row.get("responsible_id") else None),
                "contragent_from_id": _sanitize_uuid(rf.get("contragent_from_id"), valid_uuids),
                "contragent_to_id": _sanitize_uuid(rf.get("contragent_to_id"), valid_uuids)
                or (str(row["contragent_to_id"]) if row.get("contragent_to_id") else None),
                "account_id": matched_account_id or _sanitize_uuid(rf.get("account_id"), valid_uuids),
                "type_id": _sanitize_uuid(rf.get("type_id"), valid_uuids),
                "currency_id": str(row["currency_id"]) if row.get("currency_id") else None,
                "amount": rf.get("amount") if rf.get("amount") is not None else row.get("amount"),
                "operation_date": rf.get("operation_date") or row.get("operation_date"),
            }
            op_time = rf.get("operation_time") or row.get("operation_time")
            tx_name = _normalize_tx_name(rf.get("transaction_name"), max_len=250)

            missing_fields = [f for f in REQUIRED_STAGING_FIELDS if resolved.get(f) is None]
            if (row.get("receipt_document_kind") or "other") == "activity_history":
                missing_fields.append("document_kind:activity_history")

            target_status = st_review if missing_fields else st_reviewed
            with conn.transaction():
                db_execute(
                    conn,
                    "UPDATE_PRE_STAGING_ENRICHED",
                    (
                        target_status,
                        tx_name,
                        resolved["entity_id"],
                        resolved["operation_date"],
                        resolved["operation_date"],
                        op_time,
                        resolved["category_id"],
                        resolved["responsible_id"],
                        resolved["contragent_from_id"],
                        resolved["contragent_to_id"],
                        resolved["account_id"],
                        resolved["type_id"],
                        resolved["amount"],
                        notes_summary,
                        json.dumps(suggestions, ensure_ascii=False),
                        missing_fields,
                        pre_staging_id,
                    ),
                )
                if not missing_fields:
                    db_execute(conn, "PROMOTE_PRE_STAGING_TO_STAGING", (st_reviewed, pre_staging_id))
                    db_execute(conn, "UPDATE_PRE_STAGING_STATUS", (st_posted, pre_staging_id))
        except Exception as exc:
            logging.exception(f"pre_staging {pre_staging_id}: Ошибка обогащения: {exc}")
            with conn.transaction():
                db_execute(conn, "UPDATE_PRE_STAGING_STATUS", (st_error, pre_staging_id))
