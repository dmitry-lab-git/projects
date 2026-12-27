import reflex as rx
from pwa.state.staging_audit import StagingAuditState

def _dynamic_table(columns, rows, empty_text: str) -> rx.Component:
    return rx.cond(
        rows,
        rx.box(
            rx.table.root(
                rx.table.header(
                    rx.table.row(
                        rx.foreach(
                            columns,
                            lambda col: rx.table.column_header_cell(col, white_space="nowrap"),
                        ),
                    ),
                ),
                rx.table.body(
                    rx.foreach(
                        rows,
                        lambda row: rx.table.row(
                            rx.foreach(
                                columns,
                                lambda col: rx.table.cell(row[col], white_space="nowrap"),
                            ),
                        ),
                    ),
                ),
                width="100%",
            ),
            width="100%",
            overflow_x="auto",
        ),
        rx.text(empty_text, size="2", color="gray"),
    )

def _action_row(
    label: str,
    description: str,
    color_scheme: str,
    variant: str,
    on_click,
) -> rx.Component:
    return rx.hstack(
        rx.button(
            label,
            size="3",
            variant=variant,
            color_scheme=color_scheme,
            width="290px",
            flex_shrink="0",
            white_space="nowrap",
            disabled=StagingAuditState.is_loading,
            on_click=on_click,
            cursor="pointer",
        ),
        rx.text(description, size="2", color="gray"),
        spacing="4",
        align="center",
        padding_y="0.75rem",
        border_bottom="1px solid var(--gray-4)",
        width="100%",
    )

def _pipeline_controls() -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.heading("Порядок обработки черновиков и чеков", size="4"),
            _action_row(
                "1. Пронумеровать черновики",
                "audit.assign_transaction_codes() — присваивает хронологические коды (code) черновикам.",
                "blue",
                "soft",
                StagingAuditState.assign_codes,
            ),
            _action_row(
                "Снять нумерацию",
                "audit.rollback_assigned_codes() — откатывает коды у непроведённых записей после правки.",
                "amber",
                "outline",
                lambda: StagingAuditState.request_confirm("rollback_codes"),
            ),
            _action_row(
                "2. Отметить проверенными",
                "audit.mass_review_transactions() — переводит проверенные черновики в статус REVIEWED.",
                "indigo",
                "soft",
                StagingAuditState.mass_review,
            ),
            _action_row(
                "3. Провести в основной реестр",
                "audit.post_reviewed_transactions() — переносит записи REVIEWED в целевую public.transactions.",
                "green",
                "soft",
                lambda: StagingAuditState.request_confirm("post_reviewed"),
            ),
            _action_row(
                "4. Пересчитать балансы",
                "public.refresh_ledger() — пересчитывает накопительные балансы счетов в public.ledger.",
                "gray",
                "soft",
                StagingAuditState.refresh_ledger,
            ),
            _action_row(
                "5. Связать чеки с операциями",
                "public.update_receipts_from_transactions() — привязывает чеки (включая сплит из 2+ частей).",
                "teal",
                "soft",
                StagingAuditState.link_receipts,
            ),
            rx.cond(
                StagingAuditState.last_action_result != "",
                rx.callout(
                    StagingAuditState.last_action_result,
                    icon="info",
                    color_scheme="gray",
                    size="1",
                    width="100%",
                ),
            ),
            spacing="0",
            width="100%",
        ),
        width="100%",
    )

@rx.page(route="/staging-audit", on_load=StagingAuditState.load_audit_data)
def staging_audit_page() -> rx.Component:
    return rx.container(
        rx.vstack(
            rx.hstack(
                rx.vstack(
                    rx.link("← Назад в меню", href="/"),
                    rx.heading("Аудит и проведение черновиков", size="6"),
                    align_items="start",
                    spacing="1",
                ),
                rx.spacer(),
                rx.button(
                    rx.icon(tag="refresh-cw"),
                    "Обновить",
                    loading=StagingAuditState.is_loading,
                    on_click=StagingAuditState.load_audit_data,
                    variant="soft",
                    color_scheme="gray",
                    size="2",
                    cursor="pointer",
                ),
                width="100%",
                align="center",
            ),
            _pipeline_controls(),
            rx.card(
                rx.vstack(
                    rx.hstack(
                        rx.heading("Непроведённые черновики", size="4"),
                        rx.spacer(),
                        rx.badge(
                            f"Записей: {StagingAuditState.unposted_count}",
                            color_scheme="blue",
                            variant="soft",
                        ),
                        width="100%",
                        align="center",
                    ),
                    _dynamic_table(
                        StagingAuditState.unposted_columns,
                        StagingAuditState.unposted_rows,
                        "Непроведённых черновиков нет.",
                    ),
                    spacing="3",
                    width="100%",
                ),
                width="100%",
            ),
            rx.card(
                rx.vstack(
                    rx.hstack(
                        rx.heading("Чеки без привязки к операциям", size="4"),
                        rx.spacer(),
                        rx.badge(
                            f"Чеков: {StagingAuditState.unlinked_count}",
                            color_scheme="amber",
                            variant="soft",
                        ),
                        width="100%",
                        align="center",
                    ),
                    _dynamic_table(
                        StagingAuditState.unlinked_columns,
                        StagingAuditState.unlinked_rows,
                        "Все чеки привязаны к операциям.",
                    ),
                    spacing="3",
                    width="100%",
                ),
                width="100%",
            ),
            rx.alert_dialog.root(
                rx.alert_dialog.content(
                    rx.alert_dialog.title(StagingAuditState.confirm_title),
                    rx.alert_dialog.description(StagingAuditState.confirm_description),
                    rx.hstack(
                        rx.button(
                            "Отмена",
                            variant="outline",
                            color_scheme="gray",
                            on_click=StagingAuditState.cancel_confirm,
                            cursor="pointer",
                        ),
                        rx.button(
                            "Подтвердить",
                            variant="soft",
                            color_scheme="green",
                            on_click=StagingAuditState.execute_confirmed,
                            cursor="pointer",
                        ),
                        justify="end",
                        spacing="2",
                        margin_top="1rem",
                        width="100%",
                    ),
                    max_width="460px",
                ),
                open=StagingAuditState.is_confirm_open,
            ),
            spacing="4",
            padding_y="1.5rem",
            padding_x="2rem",
            width="100%",
        ),
        max_width="1280px",
        width="100%",
        margin_x="auto",
    )
