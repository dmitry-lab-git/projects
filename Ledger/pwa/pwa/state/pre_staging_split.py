from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4
from sqlalchemy import text

from pwa.state.pre_staging_repo import fetch_pre_staging_row

QUEUE_REQUIRED_FIELDS = ("account_id", "entity_id", "category_id", "contragent_to_id")

def _clean_uuid(val: str | None) -> str | None:
    raw = (val or "").strip()
    return raw if raw else None

def _calc_missing(values: dict) -> list[str]:
    return [f for f in QUEUE_REQUIRED_FIELDS if not (values.get(f) or "").strip()]

def split_pre_staging_row(
    session,
    parent_id: str,
    parent_remaining_amount: Decimal,
    parent_fields: dict,
    derived_payload: dict,
) -> str:
    parent_row = fetch_pre_staging_row(session, parent_id)
    if not parent_row:
        raise ValueError("Исходная запись не найдена в очереди pre-staging.")

    now_utc = datetime.now(timezone.utc)
    derived_id = str(uuid4())
    derived_amount = Decimal(derived_payload["amount"])

    parent_missing = _calc_missing(parent_fields)
    derived_missing = _calc_missing(derived_payload)

    base_note = (parent_row.get("raw_notes") or "").strip()
    split_tag = f"Сплит от {parent_id}"
    derived_note = f"{base_note}\n{split_tag}".strip() if base_note else split_tag

    session.exec(
        text("""
            UPDATE processing.pre_staging_transactions
            SET
                amount = :remaining_amount,
                account_id = CAST(:account_id AS uuid),
                entity_id = CAST(:entity_id AS uuid),
                category_id = CAST(:category_id AS uuid),
                contragent_from_id = CAST(:contragent_from_id AS uuid),
                contragent_to_id = CAST(:contragent_to_id AS uuid),
                type_id = CAST(:type_id AS uuid),
                currency_id = CAST(:currency_id AS uuid),
                responsible_id = CAST(:responsible_id AS uuid),
                missing_fields = :missing_fields,
                updated_at = :updated_at
            WHERE id = CAST(:id AS uuid)
        """),
        params={
            "id": parent_id,
            "remaining_amount": parent_remaining_amount,
            "account_id": _clean_uuid(parent_fields.get("account_id")),
            "entity_id": _clean_uuid(parent_fields.get("entity_id")),
            "category_id": _clean_uuid(parent_fields.get("category_id")),
            "contragent_from_id": _clean_uuid(parent_fields.get("contragent_from_id")),
            "contragent_to_id": _clean_uuid(parent_fields.get("contragent_to_id")),
            "type_id": _clean_uuid(parent_fields.get("type_id")),
            "currency_id": _clean_uuid(parent_fields.get("currency_id")),
            "responsible_id": _clean_uuid(parent_fields.get("responsible_id")),
            "missing_fields": parent_missing,
            "updated_at": now_utc,
        },
    )

    session.exec(
        text("""
            INSERT INTO processing.pre_staging_transactions (
                id,
                source_extraction_id,
                source_type,
                source_id,
                status_id,
                created_at,
                updated_at,
                transaction_name,
                registration_date,
                operation_date,
                operation_time,
                entity_id,
                category_id,
                responsible_id,
                contragent_from_id,
                contragent_to_id,
                account_id,
                type_id,
                amount,
                currency_id,
                raw_notes,
                missing_fields
            ) VALUES (
                CAST(:id AS uuid),
                CAST(:source_extraction_id AS uuid),
                :source_type,
                NULL,
                CAST(:status_id AS uuid),
                :created_at,
                :updated_at,
                :transaction_name,
                :registration_date,
                :operation_date,
                :operation_time,
                CAST(:entity_id AS uuid),
                CAST(:category_id AS uuid),
                CAST(:responsible_id AS uuid),
                CAST(:contragent_from_id AS uuid),
                CAST(:contragent_to_id AS uuid),
                CAST(:account_id AS uuid),
                CAST(:type_id AS uuid),
                :amount,
                CAST(:currency_id AS uuid),
                :raw_notes,
                :missing_fields
            )
        """),
        params={
            "id": derived_id,
            "source_extraction_id": str(parent_row["source_extraction_id"]),
            "source_type": parent_row["source_type"],
            "status_id": str(parent_row["status_id"]),
            "created_at": now_utc,
            "updated_at": now_utc,
            "transaction_name": derived_payload["transaction_name"],
            "registration_date": parent_row.get("registration_date"),
            "operation_date": parent_row.get("operation_date"),
            "operation_time": parent_row.get("operation_time"),
            "entity_id": _clean_uuid(derived_payload.get("entity_id")),
            "category_id": _clean_uuid(derived_payload.get("category_id")),
            "responsible_id": _clean_uuid(derived_payload.get("responsible_id")),
            "contragent_from_id": _clean_uuid(derived_payload.get("contragent_from_id")),
            "contragent_to_id": _clean_uuid(derived_payload.get("contragent_to_id")),
            "account_id": _clean_uuid(derived_payload.get("account_id")),
            "type_id": _clean_uuid(derived_payload.get("type_id")),
            "amount": derived_amount,
            "currency_id": _clean_uuid(derived_payload.get("currency_id")),
            "raw_notes": derived_note,
            "missing_fields": derived_missing,
        },
    )
    session.commit()
    return derived_id

def delete_pre_staging_row(session, item_id: str, reason: str) -> None:
    clean_reason = (reason or '').strip()
    if not clean_reason:
        raise ValueError("Укажите причину скрытия записи из очереди.")
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    tag = f"[АРХИВ: скрыто из очереди | {stamp} | {clean_reason}]"
    session.exec(
        text("""
            UPDATE processing.pre_staging_transactions
            SET
                raw_notes = CASE
                    WHEN COALESCE(raw_notes, '') = '' THEN :tag
                    ELSE raw_notes || E'\n' || :tag
                END,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = CAST(:id AS uuid)
        """),
        params={"id": item_id, "tag": tag},
    )
    session.commit()
