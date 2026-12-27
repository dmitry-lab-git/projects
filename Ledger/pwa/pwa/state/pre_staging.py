import reflex as rx
from datetime import datetime
from decimal import Decimal

from pwa.models.pre_staging import AiSuggestionOption
from pwa.state.pre_staging_split_state import PreStagingSplitMixin
from pwa.state.pre_staging_repo import (
    fetch_imported_queue,
    fetch_pre_staging_row,
    fetch_templates_and_dicts,
    publish_to_staging,
)

MANUAL_FIELD_ORDER: list[tuple[str, str]] = [
    ("account_id", "Счет списания / зачисления"),
    ("contragent_to_id", "Контрагент акцептор (получатель)"),
    ("entity_id", "Направленность операции"),
    ("category_id", "Категория"),
    ("contragent_from_id", "Контрагент донор (источник)"),
    ("type_id", "Тип операции"),
    ("responsible_id", "Ответственный"),
    ("currency_id", "Валюта"),
]


class PreStagingState(PreStagingSplitMixin):
    @rx.var
    def queue_count(self) -> int:
        return len(self.items)

    @rx.var
    def has_selected_item(self) -> bool:
        return bool(self.selected_id)

    @rx.var
    def pending_manual_fields(self) -> list[tuple[str, str]]:
        vals = {
            "account_id": self.account_id,
            "contragent_to_id": self.contragent_to_id,
            "entity_id": self.entity_id,
            "category_id": self.category_id,
            "contragent_from_id": self.contragent_from_id,
            "type_id": self.type_id,
            "responsible_id": self.responsible_id,
            "currency_id": self.currency_id,
        }
        return [(k, lbl) for k, lbl in MANUAL_FIELD_ORDER if not vals.get(k)]

    @rx.var
    def current_manual_field_key(self) -> str:
        pending = self.pending_manual_fields
        return pending[min(self.manual_step_idx, len(pending) - 1)][0] if pending else ""

    @rx.var
    def current_manual_field_label(self) -> str:
        pending = self.pending_manual_fields
        if not pending:
            return "Все обязательные поля заполнены"
        idx = min(self.manual_step_idx, len(pending) - 1)
        return f"Поле {idx + 1} из {len(pending)}: {pending[idx][1]}"

    @rx.var
    def current_ai_suggestions(self) -> list[AiSuggestionOption]:
        key = self.current_manual_field_key
        raw_list = self.ai_suggestions_raw.get(key, []) if key and isinstance(self.ai_suggestions_raw, dict) else []
        if not isinstance(raw_list, list):
            return []
        out: list[AiSuggestionOption] = []
        for s in raw_list:
            if isinstance(s, dict) and s.get("id"):
                try:
                    pct = int(round(float(s.get("confidence", 0)) * 100))
                except (ValueError, TypeError):
                    pct = 0
                out.append(AiSuggestionOption(
                    id=str(s["id"]),
                    code=str(s.get("code") or ""),
                    name=str(s.get("name") or "Без названия"),
                    reason=str(s.get("reason") or ""),
                    confidence_pct=pct,
                ))
        return out

    @rx.var
    def is_ready_to_approve(self) -> bool:
        return all([
            self.selected_id, self.transaction_name.strip(), self.amount.strip(),
            self.operation_date.strip(), self.currency_id, self.type_id,
            self.entity_id, self.category_id, self.responsible_id,
            self.contragent_from_id, self.contragent_to_id, self.account_id,
        ])

    @rx.event
    def next_manual_step(self):
        if self.pending_manual_fields:
            self.manual_step_idx = (self.manual_step_idx + 1) % len(self.pending_manual_fields)

    @rx.event
    def apply_ai_suggestion(self, suggestion_id: str):
        key = self.current_manual_field_key
        if key and suggestion_id:
            setattr(self, key, str(suggestion_id))
            self.manual_step_idx = 0

    @rx.event
    def load_page_data(self):
        self.is_loading = True
        self.error_message = ""
        try:
            with rx.session() as session:
                self.items = fetch_imported_queue(session)
                refs = fetch_templates_and_dicts(session)

            self.templates_data = refs["templates_data"]
            self.template_options = refs["template_options"]
            self.filtered_entities = refs["entities"]
            self.filtered_categories = refs["categories"]
            self.filtered_contragents = refs["contragents"]
            self.filtered_accounts = refs["accounts"]
            self.filtered_types = refs["types"]
            self.filtered_currencies = refs["currencies"]
            self.filtered_responsibles = refs["responsibles"]

            if self.items:
                if not any(i.id == self.selected_id for i in self.items):
                    self.select_item(self.items[0].id)
            else:
                self.selected_id = ""
        except Exception as e:
            self.error_message = f"Ошибка загрузки: {str(e)}"
        finally:
            self.is_loading = False

    @rx.event
    def select_item(self, item_id: str):
        self.selected_id = str(item_id)
        self.selected_template_id = ""
        self.manual_step_idx = 0
        with rx.session() as session:
            row = fetch_pre_staging_row(session, self.selected_id)
        if not row:
            return
        self.transaction_name = row["transaction_name"] or ""
        self.amount = str(row["amount"]) if row["amount"] is not None else ""
        self.operation_date = row["operation_date"].isoformat() if row["operation_date"] else datetime.now().date().isoformat()
        self.operation_time = row["operation_time"].strftime("%H:%M") if row["operation_time"] else "00:00"
        for f in ("currency_id", "type_id", "entity_id", "category_id", "responsible_id", "contragent_from_id", "contragent_to_id", "account_id"):
            setattr(self, f, str(row[f]) if row[f] else "")
        self.raw_notes = row["raw_notes"] or ""
        self.ai_suggestions_raw = row["ai_suggestions"] if isinstance(row["ai_suggestions"], dict) else {}

    @rx.event
    def apply_template(self, template_id: str | list):
        tid = template_id[0] if isinstance(template_id, list) and template_id else str(template_id or "")
        if not tid:
            return
        self.selected_template_id = tid
        tpl = next((t for t in self.templates_data if t["id"] == tid), None)
        if not tpl:
            return
        for f in ("transaction_name", "amount", "currency_id", "type_id", "entity_id", "category_id", "responsible_id", "contragent_from_id", "contragent_to_id", "account_id"):
            if not getattr(self, f).strip() and tpl.get(f):
                setattr(self, f, tpl[f])
        return rx.toast.info("Недостающие поля заполнены из шаблона.")

    @rx.event
    def approve_and_publish(self):
        if not self.is_ready_to_approve:
            return rx.toast.error("Заполните все обязательные поля перед утверждением!")
        current = next((i for i in self.items if i.id == self.selected_id), None)
        if not current:
            return rx.toast.error("Запись не найдена в очереди!")
        try:
            raw_amt = self.amount.replace(",", ".")
            Decimal(raw_amt)
            op_date = datetime.strptime(self.operation_date, "%Y-%m-%d").date()
            op_time = datetime.strptime(self.operation_time, "%H:%M" if len(self.operation_time) == 5 else "%H:%M:%S").time()
            payload = {
                "transaction_name": self.transaction_name.strip(),
                "amount": raw_amt,
                "operation_date": op_date,
                "operation_time": op_time,
                "entity_id": self.entity_id,
                "category_id": self.category_id,
                "responsible_id": self.responsible_id,
                "contragent_from_id": self.contragent_from_id,
                "contragent_to_id": self.contragent_to_id,
                "account_id": self.account_id,
                "type_id": self.type_id,
                "currency_id": self.currency_id,
                "template_id": self.selected_template_id,
            }
            with rx.session() as session:
                publish_to_staging(session, self.selected_id, current.source_extraction_id, payload)
            self.selected_id = ""
            self.load_page_data()
            return rx.toast.success("Утверждено и отправлено в Staging (NEED_REVIEW)!")
        except Exception as e:
            return rx.toast.error(f"Ошибка при сохранении: {str(e)}")
