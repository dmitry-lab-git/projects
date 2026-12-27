import reflex as rx
from decimal import Decimal, InvalidOperation

from pwa.state.pre_staging_fields import PreStagingFormBase
from pwa.state.pre_staging_repo import fetch_pre_staging_row
from pwa.state.pre_staging_split import delete_pre_staging_row, split_pre_staging_row

def _parse_decimal(raw: str | None) -> Decimal | None:
    text_val = (raw or "").replace(",", ".").strip()
    if not text_val:
        return None
    try:
        return Decimal(text_val)
    except InvalidOperation:
        return None

class PreStagingSplitMixin(PreStagingFormBase):
    @rx.var
    def split_parent_remaining(self) -> str:
        total = _parse_decimal(self.split_base_amount)
        if total is None:
            return "—"
        part = _parse_decimal(self.split_amount) or Decimal("0")
        return f"{(total - part).quantize(Decimal('0.01'))}"

    @rx.event
    def open_split_modal(self):
        if not self.selected_id:
            return rx.toast.error("Сначала выберите транзакцию из очереди!")

        with rx.session() as session:
            row = fetch_pre_staging_row(session, self.selected_id)
        if not row or row.get("amount") is None:
            return rx.toast.error("Не удалось прочитать исходную сумму записи из БД!")

        db_total = Decimal(str(row["amount"])).quantize(Decimal("0.01"))
        self.split_base_amount = str(db_total)
        form_total = _parse_decimal(self.amount)
        if form_total is not None and form_total.quantize(Decimal("0.01")) != db_total:
            self.split_form_diff_warning = (
                f"На форме указано {form_total.quantize(Decimal('0.01'))}, "
                f"но расчёт идёт от суммы в БД: {db_total}."
            )
        else:
            self.split_form_diff_warning = ""

        self.split_error_message = ""
        base_name = self.transaction_name.strip()
        self.split_transaction_name = f"{base_name} (часть 2)" if base_name else ""
        self.split_amount = ""
        self.split_account_id = ""
        self.split_entity_id = self.entity_id
        self.split_category_id = self.category_id
        self.split_contragent_from_id = self.contragent_from_id
        self.split_contragent_to_id = self.contragent_to_id
        self.split_type_id = self.type_id
        self.split_currency_id = self.currency_id
        self.split_responsible_id = self.responsible_id
        self.is_split_modal_open = True

    @rx.event
    def close_split_modal(self):
        self.is_split_modal_open = False
        self.split_error_message = ""
        self.split_form_diff_warning = ""

    @rx.event
    def confirm_split(self):
        if not self.selected_id:
            self.split_error_message = "Исходная запись не выбрана."
            return

        part = _parse_decimal(self.split_amount)
        if part is None:
            self.split_error_message = "Введите корректную сумму производной транзакции."
            return

        with rx.session() as session:
            row = fetch_pre_staging_row(session, self.selected_id)
            if not row or row.get("amount") is None:
                self.split_error_message = "Не удалось прочитать исходную сумму записи из БД."
                return
            total = Decimal(str(row["amount"])).quantize(Decimal("0.01"))
            self.split_base_amount = str(total)

            if part <= 0 or part >= total:
                self.split_error_message = (
                    f"Сумма второй части должна быть больше 0 и меньше {total}."
                )
                return

            remaining = (total - part).quantize(Decimal("0.01"))
            parent_fields = {
                "account_id": self.account_id,
                "entity_id": self.entity_id,
                "category_id": self.category_id,
                "contragent_from_id": self.contragent_from_id,
                "contragent_to_id": self.contragent_to_id,
                "type_id": self.type_id,
                "currency_id": self.currency_id,
                "responsible_id": self.responsible_id,
            }
            derived_payload = {
                "transaction_name": self.split_transaction_name.strip() or self.transaction_name.strip(),
                "amount": str(part.quantize(Decimal("0.01"))),
                "account_id": self.split_account_id,
                "entity_id": self.split_entity_id,
                "category_id": self.split_category_id,
                "contragent_from_id": self.split_contragent_from_id,
                "contragent_to_id": self.split_contragent_to_id,
                "type_id": self.split_type_id,
                "currency_id": self.split_currency_id,
                "responsible_id": self.split_responsible_id,
            }
            try:
                split_pre_staging_row(
                    session,
                    self.selected_id,
                    remaining,
                    parent_fields,
                    derived_payload,
                )
            except Exception as e:
                self.split_error_message = f"Ошибка сплита: {e}"
                return

        self.amount = str(remaining)
        self.is_split_modal_open = False
        self.split_error_message = ""
        self.split_form_diff_warning = ""
        from pwa.state.pre_staging import PreStagingState
        return [
            PreStagingState.load_page_data,
            rx.toast.success("Транзакция разделена на две части."),
        ]

    @rx.event
    def open_delete_modal(self):
        if not self.selected_id:
            return rx.toast.error("Сначала выберите запись из очереди!")
        self.delete_reason = ""
        self.delete_error_message = ""
        self.is_delete_modal_open = True

    @rx.event
    def close_delete_modal(self):
        self.is_delete_modal_open = False
        self.delete_reason = ""
        self.delete_error_message = ""

    @rx.event
    def confirm_delete(self):
        if not self.selected_id:
            self.is_delete_modal_open = False
            return
        reason = (self.delete_reason or "").strip()
        if not reason:
            self.delete_error_message = "Укажите причину скрытия записи из очереди."
            return
        try:
            with rx.session() as session:
                delete_pre_staging_row(session, self.selected_id, reason)
        except Exception as e:
            self.delete_error_message = f"Ошибка скрытия: {e}"
            return
        self.selected_id = ""
        self.delete_reason = ""
        self.delete_error_message = ""
        self.is_delete_modal_open = False
        from pwa.state.pre_staging import PreStagingState
        return [
            PreStagingState.load_page_data,
            rx.toast.success("Запись скрыта из очереди с указанием причины."),
        ]
