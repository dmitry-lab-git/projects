from datetime import datetime
from decimal import Decimal
from uuid import UUID
from sqlalchemy import text
from sqlmodel import select

from pwa.models.pre_staging import PreStagingItemDTO
from pwa.models.transactions import TransactionTemplate, StagingTransaction
from pwa.models.dicts import DictType, DictsCurrency, Responsible

def fetch_imported_queue(session) -> list[PreStagingItemDTO]:
    rows = session.exec(text("""
        SELECT
            pst.id, pst.source_extraction_id, pst.source_type, pst.source_id,
            pst.transaction_name, pst.amount, pst.operation_date, pst.operation_time,
            pst.currency_id, pst.type_id, pst.entity_id, pst.category_id,
            pst.responsible_id, pst.contragent_from_id, pst.contragent_to_id,
            pst.account_id, pst.raw_notes, pst.missing_fields,
            pub.pub_amount, pub.pub_date, pub.pub_account_id
        FROM processing.pre_staging_transactions pst
        JOIN dicts.dict_statuses st ON pst.status_id = st.id
        LEFT JOIN LATERAL (
            SELECT
                tx.amount AS pub_amount,
                tx.operation_date AS pub_date,
                tx.account_id AS pub_account_id
            FROM audit.staging_transactions tx
            WHERE tx.source_extraction_id = pst.source_extraction_id
              AND (
                  tx.transaction_name = pst.transaction_name
                  OR ABS(tx.amount) = ABS(pst.amount)
              )
            ORDER BY (tx.transaction_name = pst.transaction_name) DESC, tx.operation_date DESC NULLS LAST
            LIMIT 1
        ) pub ON TRUE
        WHERE st.entity_type = 'TRANSACTION'
          AND st.code IN ('IMPORTED', 'NEED_REVIEW')
          AND COALESCE(pst.raw_notes, '') NOT LIKE '%[АРХИВ: скрыто из очереди%'
          AND NOT EXISTS (
              SELECT 1
              FROM audit.staging_transactions stx
              WHERE stx.source_extraction_id = pst.source_extraction_id
                AND stx.amount = pst.amount
                AND stx.account_id IS NOT DISTINCT FROM pst.account_id
                AND stx.operation_date IS NOT DISTINCT FROM pst.operation_date
          )
        ORDER BY pst.operation_date DESC NULLS LAST, pst.created_at DESC
    """)).mappings().all()

    items: list[PreStagingItemDTO] = []
    for r in rows:
        missing = list(r["missing_fields"]) if r["missing_fields"] else []
        diffs: list[str] = []
        if r["pub_amount"] is not None and r["amount"] is not None and r["pub_amount"] != r["amount"]:
            diffs.append(f"сумма {r['amount']} -> {r['pub_amount']}")
        if r["pub_date"] is not None and r["operation_date"] is not None and r["pub_date"] != r["operation_date"]:
            diffs.append(f"дата {r['operation_date']} -> {r['pub_date']}")
        if r["pub_account_id"] is not None and str(r["pub_account_id"]) != (str(r["account_id"]) if r["account_id"] else ""):
            diffs.append("изменён счёт")
        notes = r["raw_notes"] or ""
        if diffs:
            prefix = f"[Расхождение с проведённой записью: {', '.join(diffs)}]"
            notes = f"{prefix}\n{notes}".strip()
        items.append(
            PreStagingItemDTO(
                id=str(r["id"]),
                source_extraction_id=str(r["source_extraction_id"]),
                source_type=r["source_type"] or "",
                source_id=str(r["source_id"]) if r["source_id"] else "",
                transaction_name=r["transaction_name"] or "Без названия",
                amount=str(r["amount"]) if r["amount"] is not None else "",
                operation_date=r["operation_date"].isoformat() if r["operation_date"] else "",
                operation_time=r["operation_time"].strftime("%H:%M") if r["operation_time"] else "",
                currency_id=str(r["currency_id"]) if r["currency_id"] else "",
                type_id=str(r["type_id"]) if r["type_id"] else "",
                entity_id=str(r["entity_id"]) if r["entity_id"] else "",
                category_id=str(r["category_id"]) if r["category_id"] else "",
                responsible_id=str(r["responsible_id"]) if r["responsible_id"] else "",
                contragent_from_id=str(r["contragent_from_id"]) if r["contragent_from_id"] else "",
                contragent_to_id=str(r["contragent_to_id"]) if r["contragent_to_id"] else "",
                account_id=str(r["account_id"]) if r["account_id"] else "",
                raw_notes=notes,
                missing_fields=missing,
                missing_count=len(missing),
            )
        )
    return items


def fetch_pre_staging_row(session, item_id: str) -> dict | None:
    row = session.exec(
        text("SELECT * FROM processing.pre_staging_transactions WHERE id = CAST(:id AS uuid)"),
        params={"id": item_id},
    ).mappings().first()
    return dict(row) if row else None

def fetch_templates_and_dicts(session) -> dict:
    usage_rows = session.exec(text("""
        SELECT
            template_id,
            COUNT(*) FILTER (WHERE created_at >= now() - interval '30 days') AS uses_30d,
            COUNT(*) AS uses_total
        FROM audit.staging_transactions
        WHERE template_id IS NOT NULL
        GROUP BY template_id
    """)).fetchall()
    usage_by_id = {str(r[0]): (int(r[1] or 0), int(r[2] or 0)) for r in usage_rows}
    db_templates = sorted(
        session.exec(select(TransactionTemplate)).all(),
        key=lambda t: (
            -usage_by_id.get(str(t.id), (0, 0))[0],
            -usage_by_id.get(str(t.id), (0, 0))[1],
            (t.transaction_name or "").lower(),
        ),
    )
    templates_data = [
        {
            "id": str(t.id),
            "transaction_name": t.transaction_name or "",
            "amount": str(t.amount) if t.amount is not None else "",
            "currency_id": str(t.currency_id) if t.currency_id else "",
            "type_id": str(t.type_id) if t.type_id else "",
            "entity_id": str(t.entity_id) if t.entity_id else "",
            "category_id": str(t.category_id) if t.category_id else "",
            "responsible_id": str(t.responsible_id) if t.responsible_id else "",
            "contragent_from_id": str(t.contragent_from_id) if t.contragent_from_id else "",
            "contragent_to_id": str(t.contragent_to_id) if t.contragent_to_id else "",
            "account_id": str(t.account_id) if t.account_id else "",
        }
        for t in db_templates
    ]
    template_options = [
        (
            str(t.id),
            f"{t.transaction_name} · {usage_by_id[str(t.id)][1]}"
            if usage_by_id.get(str(t.id), (0, 0))[1] > 0
            else (t.transaction_name or ""),
        )
        for t in db_templates
    ]
    entities = [
        (str(r[0]), f"{r[1] or '—'} | {r[2] or 'Без категории'} | {r[3] if r[3] is not None else '—'}")
        for r in session.exec(text("""
            SELECT e.id, e.entity_name, c.category_name, e.code
            FROM dicts.entities e
            LEFT JOIN dicts.dict_categories c ON e.category_id = c.category_id
            ORDER BY e.code DESC NULLS LAST
        """)).fetchall()
    ]
    categories = [
        (str(r[0]), f"{r[1] or '—'} | {r[2] or 'Корневая'} | {r[3] if r[3] is not None else '—'}")
        for r in session.exec(text("""
            SELECT cat.id, cat.category_name, p.category_name, cat.code
            FROM dicts.dict_categories cat
            LEFT JOIN dicts.dict_categories p ON cat.parent_category_id = p.category_id
            ORDER BY cat.code DESC NULLS LAST
        """)).fetchall()
    ]
    contragents = [
        (str(r[0]), f"{r[1] or '—'} | {r[2] or '—'} | {r[3] if r[3] is not None else '—'}")
        for r in session.exec(text("""
            SELECT c.id, c.contragent_name, COALESCE(ad.address_name, cp."Адрес", '—'), c.code
            FROM dicts.contragents c
            LEFT JOIN dicts.addresses ad ON c.address_id = ad.id
            LEFT JOIN dicts.counterperyid_t_flw_037_3006 cp ON c.code = cp."CtrCode"
            ORDER BY c.code DESC NULLS LAST
        """)).fetchall()
    ]
    accounts = [
        (str(r[0]), f"{r[1] or '—'} | {r[2] or '—'} | {r[3] if r[3] is not None else '—'}")
        for r in session.exec(text("""
            SELECT a.id, a.account_name, e.entity_name, a.code
            FROM dicts.accounts a
            LEFT JOIN dicts.entities e ON a.entity_id = e.entity_id
            ORDER BY a.code DESC NULLS LAST
        """)).fetchall()
    ]
    return {
        "templates_data": templates_data,
        "template_options": template_options,
        "entities": entities,
        "categories": categories,
        "contragents": contragents,
        "accounts": accounts,
        "types": [(str(t.id), t.type_name or "") for t in session.exec(select(DictType)).all()],
        "currencies": [(str(c.id), c.currency_id or "") for c in session.exec(select(DictsCurrency)).all()],
        "responsibles": [(str(r.id), r.resp_name or "") for r in session.exec(select(Responsible)).all()],
    }

def publish_to_staging(session, pre_staging_id: str, source_extraction_id: str, payload: dict) -> None:
    status_row = session.exec(text("""
        SELECT id FROM dicts.dict_statuses
        WHERE entity_type = 'TRANSACTION' AND code = 'NEED_REVIEW'
        LIMIT 1
    """)).first()
    if not status_row:
        raise ValueError("Не найден статус NEED_REVIEW в dicts.dict_statuses")
    status_id = UUID(str(status_row[0]))
    amount_dec = Decimal(payload["amount"])
    raw_tpl = (payload.get("template_id") or "").strip()
    template_uuid = UUID(raw_tpl) if raw_tpl else None
    session.add(
        StagingTransaction(
            source_extraction_id=UUID(source_extraction_id),
            template_id=template_uuid,
            transaction_name=payload["transaction_name"],
            amount=amount_dec,
            entity_id=UUID(payload["entity_id"]),
            category_id=UUID(payload["category_id"]),
            responsible_id=UUID(payload["responsible_id"]),
            contragent_from_id=UUID(payload["contragent_from_id"]),
            contragent_to_id=UUID(payload["contragent_to_id"]),
            account_id=UUID(payload["account_id"]),
            type_id=UUID(payload["type_id"]),
            currency_id=UUID(payload["currency_id"]),
            status_id=status_id,
            operation_date=payload["operation_date"],
            operation_time=payload["operation_time"],
            registration_date=datetime.now().date(),
            created_at=datetime.now(),
        )
    )
    session.exec(text("""
        UPDATE processing.pre_staging_transactions
        SET
            transaction_name = :transaction_name, amount = :amount,
            operation_date = :operation_date, operation_time = :operation_time,
            entity_id = CAST(:entity_id AS uuid), category_id = CAST(:category_id AS uuid),
            responsible_id = CAST(:responsible_id AS uuid), contragent_from_id = CAST(:contragent_from_id AS uuid),
            contragent_to_id = CAST(:contragent_to_id AS uuid), account_id = CAST(:account_id AS uuid),
            type_id = CAST(:type_id AS uuid), currency_id = CAST(:currency_id AS uuid),
            missing_fields = '{}', status_id = CAST(:status_id AS uuid), updated_at = CURRENT_TIMESTAMP
        WHERE id = CAST(:id AS uuid)
    """), params={**payload, "id": pre_staging_id, "amount": amount_dec, "status_id": str(status_id)})
    session.commit()
