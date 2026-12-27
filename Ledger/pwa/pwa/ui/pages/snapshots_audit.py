import reflex as rx
from pwa.state.snapshots_audit import SnapshotsAuditState
from pwa.ui.components.snapshot_correction_modal import snapshot_correction_modal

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

def _attention_table() -> rx.Component:
    return rx.cond(
        SnapshotsAuditState.attention_rows,
        rx.box(
            rx.table.root(
                rx.table.header(
                    rx.table.row(
                        rx.table.column_header_cell("Действие", white_space="nowrap"),
                        rx.foreach(
                            SnapshotsAuditState.attention_columns,
                            lambda col: rx.table.column_header_cell(col, white_space="nowrap"),
                        ),
                    ),
                ),
                rx.table.body(
                    rx.foreach(
                        SnapshotsAuditState.attention_rows,
                        lambda row: rx.table.row(
                            rx.table.cell(
                                rx.button(
                                    "Создать корректировку",
                                    size="1",
                                    variant="soft",
                                    color_scheme="teal",
                                    white_space="nowrap",
                                    on_click=lambda: SnapshotsAuditState.open_correction_modal(row["snapshot_id"]),
                                    cursor="pointer",
                                ),
                                white_space="nowrap",
                            ),
                            rx.foreach(
                                SnapshotsAuditState.attention_columns,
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
        rx.text("Снимков с расхождениями нет.", size="2", color="gray"),
    )

def _action_row(label: str, description: str, color_scheme: str, variant: str, on_click) -> rx.Component:
    return rx.hstack(
        rx.button(
            label,
            size="3",
            variant=variant,
            color_scheme=color_scheme,
            width="290px",
            flex_shrink="0",
            white_space="nowrap",
            disabled=SnapshotsAuditState.is_loading,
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

def _batch_controls() -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.heading("Порядок сверки и контроля", size="4"),
            _action_row(
                "1. Проверить очередь снимков",
                "processing.process_all_pending_snapshots() — прогоняет очередь pending.",
                "blue",
                "soft",
                SnapshotsAuditState.process_all_pending,
            ),
            _action_row(
                "2. Обновить витрину счетов",
                "public.refresh_account_state_report() — пересобирает витрину активных счетов.",
                "indigo",
                "soft",
                SnapshotsAuditState.refresh_account_report,
            ),
            _action_row(
                "3. Зафиксировать проверку",
                "public.log_system_verification() — записывает отметку о системной проверке.",
                "green",
                "soft",
                SnapshotsAuditState.log_verification,
            ),
            rx.cond(
                SnapshotsAuditState.last_action_result != "",
                rx.callout(SnapshotsAuditState.last_action_result, icon="info", color_scheme="gray", size="1", width="100%"),
            ),
            spacing="0",
            width="100%",
        ),
        width="100%",
    )

def _single_snapshot_panel() -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.heading("Разбор конкретного снимка", size="4"),
            rx.hstack(
                rx.input(
                    placeholder="UUID снимка баланса",
                    value=SnapshotsAuditState.selected_snapshot_id,
                    on_change=SnapshotsAuditState.set_selected_snapshot_id,
                    flex="2",
                ),
                rx.input(
                    placeholder="Код транзакции для ручной привязки (необязательно)",
                    value=SnapshotsAuditState.manual_tr_id,
                    on_change=SnapshotsAuditState.set_manual_tr_id,
                    flex="1",
                ),
                spacing="2",
                padding_y="0.5rem",
                width="100%",
            ),
            _action_row("Показать соседние операции", "processing.get_snapshot_review_context(id) — 4 ДО и 1 ПОСЛЕ.", "gray", "soft", SnapshotsAuditState.load_review_context),
            _action_row("Сверить выбранный снимок", "processing.process_snapshot(id[, tr_id]) — авто или ручная привязка.", "blue", "soft", SnapshotsAuditState.process_single_snapshot),
            _action_row("Сбросить и перепроверить", "processing.resolve_snapshot(id, 'recheck') — сброс и прогон.", "indigo", "outline", lambda: SnapshotsAuditState.resolve_selected_snapshot("recheck")),
            _action_row("Вернуть в очередь", "processing.resolve_snapshot(id, 'pending') — возврат в pending.", "amber", "outline", lambda: SnapshotsAuditState.resolve_selected_snapshot("pending")),
            _action_row("Отклонить снимок", "processing.resolve_snapshot(id, 'rejected') — отклонить снимок.", "red", "outline", lambda: SnapshotsAuditState.resolve_selected_snapshot("rejected")),
            _dynamic_table(SnapshotsAuditState.review_columns, SnapshotsAuditState.review_rows, "Укажите UUID снимка и нажмите «Показать соседние операции»."),
            spacing="0",
            width="100%",
        ),
        width="100%",
    )

@rx.page(route="/snapshots-audit", on_load=SnapshotsAuditState.load_data)
def snapshots_audit_page() -> rx.Component:
    return rx.container(
        rx.vstack(
            rx.hstack(
                rx.vstack(
                    rx.link("← Назад в меню", href="/"),
                    rx.heading("Сверка снимков и контроль счетов", size="6"),
                    align_items="start",
                    spacing="1",
                ),
                rx.spacer(),
                rx.button(rx.icon(tag="refresh-cw"), "Обновить", loading=SnapshotsAuditState.is_loading, on_click=SnapshotsAuditState.load_data, variant="soft", color_scheme="gray", size="2", cursor="pointer"),
                width="100%",
                align="center",
            ),
            _batch_controls(),
            rx.card(
                rx.vstack(
                    rx.hstack(rx.heading("Снимки, требующие внимания", size="4"), rx.spacer(), rx.badge(f"Снимков: {SnapshotsAuditState.attention_count}", color_scheme="amber", variant="soft"), width="100%", align="center"),
                    _attention_table(),
                    spacing="3",
                    width="100%",
                ),
                width="100%",
            ),
            _single_snapshot_panel(),
            rx.card(
                rx.vstack(
                    rx.hstack(rx.heading("Состояние активных счетов", size="4"), rx.spacer(), rx.badge(f"Счетов: {SnapshotsAuditState.report_count}", color_scheme="green", variant="soft"), width="100%", align="center"),
                    _dynamic_table(SnapshotsAuditState.report_columns, SnapshotsAuditState.report_rows, "Витрина активных счетов пуста."),
                    spacing="3",
                    width="100%",
                ),
                width="100%",
            ),
            snapshot_correction_modal(),
            spacing="4",
            padding_y="1.5rem",
            padding_x="2rem",
            width="100%",
        ),
        max_width="1280px",
        width="100%",
        margin_x="auto",
    )
