import reflex as rx
from sqlalchemy import text

def _rows_to_dicts(mappings) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for r in mappings:
        out.append({k: ("" if v is None else str(v)) for k, v in dict(r).items()})
    return out

class StagingAuditState(rx.State):
    is_loading: bool = False
    last_action_result: str = ""
    confirm_action: str = ""

    unposted_rows: list[dict[str, str]] = []
    unposted_columns: list[str] = []
    unlinked_rows: list[dict[str, str]] = []
    unlinked_columns: list[str] = []

    @rx.var
    def unposted_count(self) -> int:
        return len(self.unposted_rows)

    @rx.var
    def unlinked_count(self) -> int:
        return len(self.unlinked_rows)

    @rx.var
    def is_confirm_open(self) -> bool:
        return self.confirm_action != ""

    @rx.var
    def confirm_title(self) -> str:
        if self.confirm_action == "rollback_codes":
            return "Откатить присвоенные коды?"
        if self.confirm_action == "post_reviewed":
            return "Провести REVIEWED в public.transactions?"
        return "Подтвердите действие"

    @rx.var
    def confirm_description(self) -> str:
        if self.confirm_action == "rollback_codes":
            return "Выполнится audit.rollback_assigned_codes() для непроведённых записей в staging."
        if self.confirm_action == "post_reviewed":
            return "Выполнится audit.post_reviewed_transactions(): записи REVIEWED перейдут в целевой реестр."
        return ""

    @rx.event
    def load_audit_data(self):
        self.is_loading = True
        try:
            with rx.session() as session:
                unposted = session.exec(
                    text("SELECT * FROM audit.get_unposted_transactions()")
                ).mappings().all()
                unlinked = session.exec(
                    text("SELECT * FROM processing.get_unlinked_receipts()")
                ).mappings().all()
            self.unposted_columns = list(unposted[0].keys()) if unposted else []
            self.unposted_rows = _rows_to_dicts(unposted)
            self.unlinked_columns = list(unlinked[0].keys()) if unlinked else []
            self.unlinked_rows = _rows_to_dicts(unlinked)
        except Exception as e:
            self.last_action_result = f"Ошибка загрузки: {e}"
            return rx.toast.error(f"Ошибка загрузки staging: {e}")
        finally:
            self.is_loading = False

    def _run_sql_proc(self, label: str, sql: str):
        self.is_loading = True
        try:
            with rx.session() as session:
                res = session.exec(text(sql)).fetchall()
                session.commit()
            summary = ", ".join(str(r[0]) if len(r) == 1 else str(tuple(r)) for r in res[:5])
            self.last_action_result = f"{label}: {summary or 'выполнено'}"
        except Exception as e:
            self.last_action_result = f"{label} — ошибка: {e}"
            return rx.toast.error(f"Ошибка ({label}): {e}")
        finally:
            self.is_loading = False
        return [
            StagingAuditState.load_audit_data,
            rx.toast.success(f"{label}: готово"),
        ]

    @rx.event
    def assign_codes(self):
        return self._run_sql_proc("Присвоение кодов", "SELECT audit.assign_transaction_codes()")

    @rx.event
    def mass_review(self):
        return self._run_sql_proc("Перевод в REVIEWED", "SELECT audit.mass_review_transactions()")

    @rx.event
    def refresh_ledger(self):
        return self._run_sql_proc("Пересчёт Ledger", "SELECT public.refresh_ledger()")

    @rx.event
    def link_receipts(self):
        return self._run_sql_proc("Связывание чеков", "SELECT public.update_receipts_from_transactions()")

    @rx.event
    def request_confirm(self, action: str):
        self.confirm_action = action

    @rx.event
    def cancel_confirm(self):
        self.confirm_action = ""

    @rx.event
    def execute_confirmed(self):
        action = self.confirm_action
        self.confirm_action = ""
        if action == "rollback_codes":
            return self._run_sql_proc("Откат кодов", "SELECT audit.rollback_assigned_codes()")
        if action == "post_reviewed":
            return self._run_sql_proc("Проведение в Ledger", "SELECT audit.post_reviewed_transactions()")
