import reflex as rx
from pwa.state.snapshots_audit import SnapshotsAuditState

def _preview_row(label: str, value) -> rx.Component:
    return rx.hstack(
        rx.text(label, size="2", color="gray", width="180px", flex_shrink="0"),
        rx.text(value, size="2", weight="medium"),
        width="100%",
        padding_y="0.35rem",
        border_bottom="1px solid var(--gray-4)",
        align="center",
    )

def snapshot_correction_modal() -> rx.Component:
    p = SnapshotsAuditState.correction_preview
    return rx.alert_dialog.root(
        rx.alert_dialog.content(
            rx.alert_dialog.title("Корректировка по снимку баланса"),
            rx.alert_dialog.description(
                "Все поля будущей транзакции заполнены автоматически по шаблону и снимку. "
                "Выберите ответственного для подписи операции."
            ),
            rx.vstack(
                _preview_row("Снимок (UUID):", p["snapshot_id"]),
                _preview_row("Шаблон:", p["template_name"]),
                _preview_row("Название операции:", p["transaction_name"]),
                _preview_row("Счёт:", p["account_label"]),
                _preview_row("Расхождение снимка:", p["discrepancy"]),
                _preview_row("Сумма корректировки:", p["amount"]),
                _preview_row("Направленность:", p["entity_name"]),
                _preview_row("Категория:", p["category_name"]),
                _preview_row("Тип / Валюта:", f"{p['type_name']} · {p['currency_name']}"),
                _preview_row("Донор → Акцептор:", f"{p['contragent_from_name']} → {p['contragent_to_name']}"),
                _preview_row("Дата и время:", f"{p['operation_date']} {p['operation_time']}"),
                rx.vstack(
                    rx.text("Ответственный (подпись):", size="2", weight="bold"),
                    rx.select.root(
                        rx.select.trigger(placeholder="Выберите ответственного...", width="100%"),
                        rx.select.content(
                            rx.foreach(
                                SnapshotsAuditState.responsible_options,
                                lambda item: rx.select.item(item[1], value=item[0]),
                            ),
                        ),
                        value=SnapshotsAuditState.correction_responsible_id,
                        on_change=SnapshotsAuditState.set_correction_responsible_id,
                        width="100%",
                    ),
                    spacing="1",
                    padding_top="0.75rem",
                    width="100%",
                ),
                spacing="0",
                margin_top="0.75rem",
                width="100%",
            ),
            rx.hstack(
                rx.link(
                    rx.button(
                        "К проведению черновиков →",
                        variant="ghost",
                        color_scheme="gray",
                        size="2",
                        cursor="pointer",
                    ),
                    href="/staging-audit",
                ),
                rx.spacer(),
                rx.button(
                    "Отмена",
                    variant="outline",
                    color_scheme="gray",
                    on_click=SnapshotsAuditState.close_correction_modal,
                    cursor="pointer",
                ),
                rx.button(
                    "Подписать и создать в Staging",
                    variant="soft",
                    color_scheme="green",
                    disabled=SnapshotsAuditState.correction_responsible_id == "",
                    on_click=SnapshotsAuditState.confirm_correction_draft,
                    cursor="pointer",
                ),
                align="center",
                spacing="2",
                margin_top="1rem",
                width="100%",
            ),
            max_width="560px",
        ),
        open=SnapshotsAuditState.is_correction_modal_open,
    )
