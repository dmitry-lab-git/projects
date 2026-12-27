from uuid import UUID
import reflex as rx
from sqlalchemy import text
from pwa.state.snapshot_correction import (
    build_correction_preview,
    insert_correction_draft,
)

def _rows_to_dicts(mappings) -> list[dict[str, str]]:
    return [
        {k: ("" if v is None else str(v)) for k, v in dict(r).items()}
        for r in mappings
    ]

class SnapshotsAuditState(rx.State):
    is_loading: bool = False
    last_action_result: str = ""

    attention_columns: list[str] = []
    attention_rows: list[dict[str, str]] = []
    report_columns: list[str] = []
    report_rows: list[dict[str, str]] = []

    selected_snapshot_id: str = ""
    manual_tr_id: str = ""
    review_columns: list[str] = []
    review_rows: list[dict[str, str]] = []

    is_correction_modal_open: bool = False
    correction_preview: dict[str, str] = {}
    correction_responsible_id: str = ""
    responsible_options: list[tuple[str, str]] = []

    @rx.var
    def attention_count(self) -> int:
        return len(self.attention_rows)

    @rx.var
    def report_count(self) -> int:
        return len(self.report_rows)

    @rx.event
    def set_selected_snapshot_id(self, v: str):
        self.selected_snapshot_id = v

    @rx.event
    def set_manual_tr_id(self, v: str):
        self.manual_tr_id = v

    @rx.event
    def set_correction_responsible_id(self, v: str):
        self.correction_responsible_id = v

    @rx.event
    def load_data(self):
        self.is_loading = True
        try:
            with rx.session() as session:
                att = session.exec(
                    text("SELECT * FROM processing.get_attention_snapshots()")
                ).mappings().all()
                rep = session.exec(
                    text("SELECT * FROM reports.v_active_account_report")
                ).mappings().all()
            self.attention_columns = list(att[0].keys()) if att else []
            self.attention_rows = _rows_to_dicts(att)
            self.report_columns = list(rep[0].keys()) if rep else []
            self.report_rows = _rows_to_dicts(rep)
        except Exception as e:
            self.last_action_result = f"Ошибка загрузки: {e}"
            return rx.toast.error(f"Ошибка загрузки сверки: {e}")
        finally:
            self.is_loading = False

    def _run_sql(self, label: str, sql: str, params: dict | None = None):
        self.is_loading = True
        try:
            with rx.session() as session:
                res = session.exec(text(sql), params=params or {}).fetchall()
                session.commit()
            summary = ", ".join(str(r[0]) if len(r) == 1 else str(tuple(r)) for r in res[:5])
            self.last_action_result = f"{label}: {summary or 'выполнено'}"
        except Exception as e:
            self.last_action_result = f"{label} — ошибка: {e}"
            return rx.toast.error(f"Ошибка ({label}): {e}")
        finally:
            self.is_loading = False
        return [
            SnapshotsAuditState.load_data,
            rx.toast.success(f"{label}: готово"),
        ]

    @rx.event
    def process_all_pending(self):
        return self._run_sql(
            "Прогон очереди pending",
            "SELECT * FROM processing.process_all_pending_snapshots()",
        )

    @rx.event
    def refresh_account_report(self):
        return self._run_sql(
            "Пересборка витрины счетов",
            "SELECT public.refresh_account_state_report()",
        )

    @rx.event
    def log_verification(self):
        return self._run_sql(
            "Отметка системной проверки",
            "SELECT public.log_system_verification()",
        )

    def _valid_snapshot_uuid(self) -> str | None:
        raw = (self.selected_snapshot_id or "").strip()
        if not raw:
            return None
        try:
            return str(UUID(raw))
        except ValueError:
            return None

    @rx.event
    def load_review_context(self):
        snap_id = self._valid_snapshot_uuid()
        if not snap_id:
            return rx.toast.error("Введите корректный UUID снимка.")
        try:
            with rx.session() as session:
                rows = session.exec(
                    text("SELECT * FROM processing.get_snapshot_review_context(CAST(:id AS uuid))"),
                    params={"id": snap_id},
                ).mappings().all()
            self.review_columns = list(rows[0].keys()) if rows else []
            self.review_rows = _rows_to_dicts(rows)
            self.last_action_result = f"Контекст снимка {snap_id}: строк {len(rows)}"
        except Exception as e:
            return rx.toast.error(f"Ошибка контекста: {e}")

    @rx.event
    def process_single_snapshot(self):
        snap_id = self._valid_snapshot_uuid()
        if not snap_id:
            return rx.toast.error("Введите корректный UUID снимка.")
        raw_tr = (self.manual_tr_id or "").strip()
        if raw_tr:
            if not raw_tr.isdigit():
                return rx.toast.error("tr_id должен быть целым числом.")
            return self._run_sql(
                "Ручная привязка снимка",
                "SELECT * FROM processing.process_snapshot(CAST(:id AS uuid), :tr_id)",
                {"id": snap_id, "tr_id": int(raw_tr)},
            )
        return self._run_sql(
            "Авто-сверка снимка",
            "SELECT * FROM processing.process_snapshot(CAST(:id AS uuid))",
            {"id": snap_id},
        )

    @rx.event
    def resolve_selected_snapshot(self, mode: str):
        snap_id = self._valid_snapshot_uuid()
        if not snap_id:
            return rx.toast.error("Введите корректный UUID снимка.")
        return self._run_sql(
            f"Статус снимка ({mode})",
            "SELECT processing.resolve_snapshot(CAST(:id AS uuid), :mode)",
            {"id": snap_id, "mode": mode},
        )

    @rx.event
    def open_correction_modal(self, snapshot_id: str):
        target = next(
            (r for r in self.attention_rows if (r.get("snapshot_id") or r.get("id")) == snapshot_id),
            None,
        )
        if not target:
            return rx.toast.error("Снимок не найден в списке расхождений.")
        try:
            with rx.session() as session:
                data = build_correction_preview(session, target)
            self.selected_snapshot_id = snapshot_id
            self.correction_preview = data["preview"]
            self.responsible_options = data["responsibles"]
            self.correction_responsible_id = data["default_responsible_id"]
            self.is_correction_modal_open = True
        except Exception as e:
            return rx.toast.error(f"Не удалось подготовить корректировку: {e}")

    @rx.event
    def close_correction_modal(self):
        self.is_correction_modal_open = False

    @rx.event
    def confirm_correction_draft(self):
        try:
            with rx.session() as session:
                insert_correction_draft(session, self.correction_preview, self.correction_responsible_id)
            name = self.correction_preview.get("transaction_name", "Корректировка")
            amount = self.correction_preview.get("amount", "")
            self.is_correction_modal_open = False
            self.last_action_result = f"Черновик «{name}» ({amount}) подписан и создан в Staging."
            return rx.toast.success(self.last_action_result)
        except Exception as e:
            return rx.toast.error(f"Ошибка записи корректировки: {e}")
