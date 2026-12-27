from datetime import datetime
from decimal import Decimal
import reflex as rx
from sqlalchemy import text
from sqlmodel import select
from pwa.models.dicts import Responsible

def _lookup_name(session, sql: str, row_id) -> str:
    if not row_id:
        return "—"
    val = session.exec(text(sql), params={"id": str(row_id)}).scalar()
    return str(val) if val else str(row_id)

def build_correction_preview(session, row: dict[str, str]) -> dict:
    snap_id = (row.get("snapshot_id") or row.get("id") or "").strip()
    raw_disc = (row.get("discrepancy") or "").strip()
    acc_code = (row.get("account_id") or "").strip()
    if not snap_id or not raw_disc or not acc_code:
        raise ValueError("У снимка не хватает snapshot_id, расхождения или кода счёта.")
    disc = Decimal(raw_disc)
    if disc == 0:
        raise ValueError("Расхождение равно 0 — корректировка не требуется.")
    corr_amount = (-disc).quantize(Decimal("0.01"))

    tpl = session.exec(text("""
        SELECT
            t.id, t.transaction_name, t.entity_id, t.category_id,
            t.responsible_id, t.contragent_from_id, t.contragent_to_id,
            t.type_id, t.currency_id
        FROM processing.transaction_templates t
        WHERE t.is_active = true
          AND t.transaction_name ILIKE '%корректиров%'
        ORDER BY (t.transaction_name = 'Корректировка') DESC, (t.account_id IS NULL) DESC, t.created_at DESC
        LIMIT 1
    """)).mappings().first()
    if not tpl:
        raise ValueError("Не найден шаблон со словом «Корректировка».")

    acc = session.exec(text("""
        SELECT id, account_name, code
        FROM dicts.accounts
        WHERE id::text = :code
           OR account_id::text = :code
           OR code = CAST(NULLIF(regexp_replace(:code, '[^0-9]', '', 'g'), '') AS integer)
        LIMIT 1
    """), params={"code": acc_code}).mappings().first()
    if not acc:
        raise ValueError(f"Не найден счёт для кода {acc_code}.")

    responsibles = [
        (str(r.id), r.resp_name or str(r.id))
        for r in session.exec(select(Responsible)).all()
    ]
    now = datetime.now()
    preview = {
        "snapshot_id": snap_id,
        "template_id": str(tpl["id"]),
        "template_name": tpl["transaction_name"] or "Корректировка",
        "transaction_name": f"{tpl['transaction_name']} ({acc['account_name']})",
        "account_id": str(acc["id"]),
        "account_label": f"{acc['account_name']} ({acc['code'] or acc_code})",
        "discrepancy": str(disc),
        "amount": str(corr_amount),
        "entity_id": str(tpl["entity_id"]) if tpl["entity_id"] else "",
        "entity_name": _lookup_name(session, "SELECT entity_name FROM dicts.entities WHERE id = CAST(:id AS uuid)", tpl["entity_id"]),
        "category_id": str(tpl["category_id"]) if tpl["category_id"] else "",
        "category_name": _lookup_name(session, "SELECT category_name FROM dicts.dict_categories WHERE id = CAST(:id AS uuid)", tpl["category_id"]),
        "type_id": str(tpl["type_id"]) if tpl["type_id"] else "",
        "type_name": _lookup_name(session, "SELECT type_name FROM dicts.dict_types WHERE id = CAST(:id AS uuid)", tpl["type_id"]),
        "currency_id": str(tpl["currency_id"]) if tpl["currency_id"] else "",
        "currency_name": _lookup_name(session, "SELECT currency_id FROM dicts.dicts_currencies WHERE id = CAST(:id AS uuid)", tpl["currency_id"]),
        "contragent_from_id": str(tpl["contragent_from_id"]) if tpl["contragent_from_id"] else "",
        "contragent_from_name": _lookup_name(session, "SELECT contragent_name FROM dicts.contragents WHERE id = CAST(:id AS uuid)", tpl["contragent_from_id"]),
        "contragent_to_id": str(tpl["contragent_to_id"]) if tpl["contragent_to_id"] else "",
        "contragent_to_name": _lookup_name(session, "SELECT contragent_name FROM dicts.contragents WHERE id = CAST(:id AS uuid)", tpl["contragent_to_id"]),
        "operation_date": now.date().isoformat(),
        "operation_time": now.strftime("%H:%M:%S"),
    }
    return {
        "preview": preview,
        "default_responsible_id": str(tpl["responsible_id"]) if tpl["responsible_id"] else "",
        "responsibles": responsibles,
    }

def insert_correction_draft(session, preview: dict[str, str], responsible_id: str) -> None:
    resp = (responsible_id or "").strip()
    if not resp:
        raise ValueError("Выберите ответственного для подписи операции.")
    st_row = session.exec(text("""
        SELECT id FROM dicts.dict_statuses
        WHERE entity_type = 'TRANSACTION' AND code = 'NEED_REVIEW'
        LIMIT 1
    """)).first()
    if not st_row:
        raise ValueError("Не найден статус NEED_REVIEW.")
    now = datetime.now()
    def _opt(key: str):
        v = (preview.get(key) or "").strip()
        return v if v else None

    session.exec(text("""
        INSERT INTO audit.staging_transactions (
            source_extraction_id, template_id, transaction_name, amount,
            entity_id, category_id, responsible_id,
            contragent_from_id, contragent_to_id, account_id,
            type_id, currency_id, status_id,
            operation_date, operation_time, registration_date, created_at
        ) VALUES (
            CAST(:src_id AS uuid), CAST(:tpl_id AS uuid), :tx_name, :amount,
            CAST(:entity_id AS uuid), CAST(:category_id AS uuid), CAST(:resp_id AS uuid),
            CAST(:c_from AS uuid), CAST(:c_to AS uuid), CAST(:acc_id AS uuid),
            CAST(:type_id AS uuid), CAST(:curr_id AS uuid), CAST(:status_id AS uuid),
            :op_date, :op_time, :reg_date, :created_at
        )
    """), params={
        "src_id": preview["snapshot_id"],
        "tpl_id": preview["template_id"],
        "tx_name": preview["transaction_name"],
        "amount": Decimal(preview["amount"]),
        "entity_id": _opt("entity_id"),
        "category_id": _opt("category_id"),
        "resp_id": resp,
        "c_from": _opt("contragent_from_id"),
        "c_to": _opt("contragent_to_id"),
        "acc_id": preview["account_id"],
        "type_id": _opt("type_id"),
        "curr_id": _opt("currency_id"),
        "status_id": str(st_row[0]),
        "op_date": datetime.strptime(preview["operation_date"], "%Y-%m-%d").date(),
        "op_time": datetime.strptime(preview["operation_time"], "%H:%M:%S").time(),
        "reg_date": now.date(),
        "created_at": now,
    })
    session.commit()
