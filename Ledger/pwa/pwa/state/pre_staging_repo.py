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
            pst.account_id, pst.raw_notes, pst.missing_fields
        FROM processing.pre_staging_transactions pst
        JOIN dicts.dict_statuses st ON pst.status_id = st.id
        WHERE st.entity_type = 'TRANSACTION'
          AND st.code IN ('IMPORTED', 'NEED_REVIEW')
          AND (
              pst.account_id IS NULL
              OR pst.entity_id IS NULL
              OR pst.category_id IS NULL
              OR pst.contragent_to_id IS NULL
              OR COALESCE(array_length(pst.missing_fields, 1), 0) > 0
          )
        ORDER BY pst.operation_date DESC NULLS LAST, pst.created_at DESC
    """)).mappings().all()

    items: list[PreStagingItemDTO] = []
    for r in rows:
        missing = list(r["missing_fields"]) if r["missing_fields"] else []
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
                raw_notes=r["raw_notes"] or "",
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
    db_templates = session.exec(select(TransactionTemplate)).all()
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
    template_options = [(str(t.id), t.transaction_name) for t in db_templates]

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
        (str(r[0]), f"{r[1] or '—'} | {r[1] or '—'} | {r[2] or '—'} | {r[3] if r[3] is not None else '—'}")
        for r in session.exec(text("""
            SELECT c.id, c.contragent_name, COALESCE(ad.address_name, cp."Адрес", '—'), c.code
            FROM dicts.contragents c
            LEFT JOIN dicts.addresses ad ON c.address_id = ad.id
            LEFT JOIN dicts.counterperyid_t_flw_037_3006 cp ON c.code = cp."CtrCode"
            ORDER BY c.code DESC NULLS LAST
        """)).fetchall()
    ]

    accounts = [
        (str(r[0]), f"{r[1] or '—'} | {r[1] or '—'} | {r[2] or '—'}({r[3] or '—'}({r[4] or '—'})) | {r[5] if r[5] is not None else '—'}")
        for r in session.exec(text("""
            SELECT a.id, a.account_name, e.entity_name, e.entity_id, a.account_id, a.code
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

    session.add(
        StagingTransaction(
            source_extraction_id=UUID(source_extraction_id),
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
            transaction_name = :transaction_name,
            amount = :amount,
            operation_date = :operation_date,
            operation_time = :operation_time,
            entity_id = CAST(:entity_id AS uuid),
            category_id = CAST(:category_id AS uuid),
            responsible_id = CAST(:responsible_id AS uuid),
            contragent_from_id = CAST(:contragent_from_id AS uuid),
            contragent_to_id = CAST(:contragent_to_id AS uuid),
            account_id = CAST(:account_id AS uuid),
            type_id = CAST(:type_id AS uuid),
            currency_id = CAST(:currency_id AS uuid),
            missing_fields = '{}',
            status_id = CAST(:status_id AS uuid),
            updated_at = CURRENT_TIMESTAMP
        WHERE id = CAST(:id AS uuid)
    """), params={**payload, "id": pre_staging_id, "amount": amount_dec, "status_id": str(status_id)})
    session.commit()
