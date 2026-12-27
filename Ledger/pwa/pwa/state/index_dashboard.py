import json
import logging
import os
import reflex as rx

from src.services.cron.jobs.metrics_updater import update_pwa_dashboard_metrics

logger = logging.getLogger(__name__)

METRICS_FILE = "/home/fujitsu-u745/Projects/digital_living_room/system_report_data.json"



def _to_int(val: str) -> int:
    try:
        return int(str(val).strip())
    except (ValueError, TypeError):
        return 0


def _pct(part: int, total: int) -> int:
    if total <= 0:
        return 0
    return max(0, min(100, round((part / total) * 100)))


class IndexState(rx.State):
    """Состояние полного дашборда Hub из system_report_data.json."""

    is_loading: bool = False
    show_extra_metrics: bool = False
    last_updated: str = "неизвестно"

    version_ver: str = "..."
    version_uvr: str = "..."
    version_date: str = ""

    transactions_count: str = "..."
    balance_snapshots: str = "..."
    verified_states: str = "..."
    pwa_staging_flow: str = "..."
    receipts_total: str = "0"
    receipts_with_blob: str = "0"
    receipts_linked: str = "0"
    expense_tx_total: str = "0"
    expense_tx_confirmed: str = "0"

    projects_implemented: str = "..."
    finished_products: str = "..."
    material_consumption: str = "..."

    repair_total: str = "0"
    repair_completed: str = "0"
    repair_planning: str = "0"
    repair_outsourced: str = "0"
    repair_outsource_share: str = "0.0%"
    repair_disposed: str = "0"

    garden_total_flowers: str = "0"
    garden_flowering: str = "0"
    garden_seeds: str = "0"
    garden_free_const_boxes: str = "0"
    garden_free_seedling_boxes: str = "0"
    garden_free_transplant_boxes: str = "0"
    garden_active_alerts: str = "0"

    recycling_period: str = "—"
    recycling_records_count: str = "0"
    recycling_rows: list[dict[str, str]] = []


    @rx.var
    def receipts_blob_pct(self) -> int:
        return _pct(_to_int(self.receipts_with_blob), _to_int(self.receipts_total))

    @rx.var
    def receipts_linked_pct(self) -> int:
        return _pct(_to_int(self.receipts_linked), _to_int(self.receipts_total))

    @rx.var
    def expense_confirmed_pct(self) -> int:
        return _pct(_to_int(self.expense_tx_confirmed), _to_int(self.expense_tx_total))

    @rx.var
    def receipts_unlinked_count(self) -> int:
        return max(0, _to_int(self.receipts_total) - _to_int(self.receipts_linked))

    @rx.var
    def expense_unconfirmed_count(self) -> int:
        return max(0, _to_int(self.expense_tx_total) - _to_int(self.expense_tx_confirmed))

    @rx.event
    def toggle_extra_metrics(self):
        self.show_extra_metrics = not self.show_extra_metrics

    @rx.event
    def load_cached_metrics(self):
        if not os.path.exists(METRICS_FILE):
            return
        try:
            with open(METRICS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)

            ver = data.get("version") or {}
            self.version_ver = str(ver.get("ver") or "VER-???")
            self.version_uvr = str(ver.get("uvr") or "UVR-???")
            self.version_date = str(ver.get("date") or "")

            dig = data.get("digital") or {}
            self.transactions_count = str(dig.get("transactions", 0))
            self.balance_snapshots = str(dig.get("balance_snapshots", 0))
            self.verified_states = str(dig.get("verified_states", 0))
            self.pwa_staging_flow = str(dig.get("pwa_staging_flow", 0))

            rec_meta = dig.get("receipts") or {}
            self.receipts_total = str(rec_meta.get("total_count", 0))
            self.receipts_with_blob = str(rec_meta.get("with_blob_count", 0))
            self.receipts_linked = str(rec_meta.get("linked_to_ledger_count", 0))
            self.expense_tx_total = str(rec_meta.get("expense_tx_total", 0))
            self.expense_tx_confirmed = str(rec_meta.get("expense_tx_confirmed", 0))

            tex = data.get("textile") or {}
            self.projects_implemented = str(tex.get("projects_implemented", 0))
            self.finished_products = str(tex.get("finished_products", 0))
            self.material_consumption = f"{tex.get('material_consumption_m', 0.0)} п.м."

            rep = data.get("repair") or {}
            self.repair_total = str(rep.get("total_projects", 0))
            self.repair_completed = str(rep.get("completed_projects", 0))
            self.repair_planning = str(rep.get("planning_projects", 0))
            self.repair_outsourced = str(rep.get("outsourced_count", 0))
            self.repair_outsource_share = f"{rep.get('outsource_share_percent', 0.0)}%"
            self.repair_disposed = str(rep.get("disposed_count", 0))

            gar = data.get("gardening") or {}
            self.garden_total_flowers = str(gar.get("total_flowers", 0))
            self.garden_flowering = str(gar.get("flowering_count", 0))
            self.garden_seeds = str(gar.get("seeds_germinating", 0))
            self.garden_free_const_boxes = str(gar.get("free_const_boxes_count", 0))
            self.garden_free_seedling_boxes = str(gar.get("free_seedling_boxes_count", 0))
            self.garden_free_transplant_boxes = str(gar.get("free_transplant_boxes_count", 0))
            self.garden_active_alerts = str(gar.get("active_alerts_count", 0))

            recyc = data.get("recycling") or {}
            self.recycling_period = str(recyc.get("period") or "—")
            raw_records = recyc.get("disposition_records") or []
            self.recycling_records_count = str(len(raw_records))
            self.recycling_rows = [
                {
                    "resource": str(r.get("resource_name") or "—"),
                    "qty": f"{float(r.get('quantity') or 0.0):.3f} {r.get('unit') or ''}".strip(),
                    "point": str(r.get("disposal_point_name") or "Не указан"),
                    "utilized_at": str(r.get("utilized_at") or "—")[:10],
                }
                for r in raw_records[:8]
            ]

            self.last_updated = str(data.get("updated_at") or "только что")
        except Exception as e:
            logger.error(f"Ошибка чтения кэша метрик: {e}")

    @rx.event
    def trigger_manual_update(self):
        self.is_loading = True
        yield

        try:
            update_pwa_dashboard_metrics(force=True)
            self.load_cached_metrics()
            return rx.toast.success("Данные Hub успешно обновлены!")
        except Exception as e:
            logger.error(f"Ошибка ручного обновления: {e}")
            return rx.toast.error("Не удалось обновить метрики.")
        finally:
            self.is_loading = False
