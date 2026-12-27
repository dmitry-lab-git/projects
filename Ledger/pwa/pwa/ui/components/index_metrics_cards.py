import reflex as rx
from pwa.state.index_dashboard import IndexState

def _kpi_tile(title: str, value, subtitle: str, href: str) -> rx.Component:
    return rx.link(
        rx.card(
            rx.vstack(
                rx.text(title, size="2", color="gray"),
                rx.heading(value, size="6"),
                rx.text(subtitle, size="1", color="gray"),
                align_items="start",
                spacing="1",
                width="100%",
            ),
            width="100%",
            variant="surface",
        ),
        href=href,
        underline="none",
        width="100%",
    )

def _progress_item(title: str, detail, pct, color_scheme: str) -> rx.Component:
    return rx.vstack(
        rx.hstack(
            rx.text(title, size="2", weight="medium"),
            rx.spacer(),
            rx.text(f"{pct}%", size="2", weight="bold"),
            width="100%",
        ),
        rx.progress(value=pct, max=100, color_scheme=color_scheme, width="100%"),
        rx.text(detail, size="1", color="gray"),
        align_items="start",
        spacing="1",
        width="100%",
    )

def _recycling_row(row: dict[str, str]) -> rx.Component:
    return rx.table.row(
        rx.table.cell(row["utilized_at"]),
        rx.table.cell(row["resource"]),
        rx.table.cell(row["qty"]),
        rx.table.cell(row["point"]),
    )

def _digital_primary_card() -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.hstack(
                rx.text("📊", size="5"),
                rx.heading("Digital (Core & Ledger)", size="4"),
                rx.spacer(),
                rx.link(
                    rx.button("+ Новая транзакция", size="1", variant="solid"),
                    href="/new-transaction",
                ),
                rx.link(
                    rx.button("Дообработка чеков", size="1", variant="soft", color_scheme="amber"),
                    href="/pre-staging",
                ),
                width="100%",
                align="center",
                spacing="2",
            ),
            rx.grid(
                _kpi_tile("Транзакции", IndexState.transactions_count, "public.transactions", "/summary-report"),
                _kpi_tile("Снимки балансов", IndexState.balance_snapshots, "acc_balance_snapshot", "/snapshots"),
                _kpi_tile("PWA Staging поток", IndexState.pwa_staging_flow, "Очередь и поток", "/pre-staging"),
                _kpi_tile("Верификации", IndexState.verified_states, "Проверенные состояния", "/active-accounts"),
                columns="4",
                spacing="3",
                width="100%",
            ),
            rx.divider(),
            rx.grid(
                _progress_item(
                    "Чеки с blob",
                    f"{IndexState.receipts_with_blob} из {IndexState.receipts_total}",
                    IndexState.receipts_blob_pct,
                    "blue",
                ),
                _progress_item(
                    "Чеки связаны с Ledger",
                    f"{IndexState.receipts_linked} из {IndexState.receipts_total} (без связи: {IndexState.receipts_unlinked_count})",
                    IndexState.receipts_linked_pct,
                    "green",
                ),
                _progress_item(
                    "Расходы с чеками",
                    f"{IndexState.expense_tx_confirmed} из {IndexState.expense_tx_total}",
                    IndexState.expense_confirmed_pct,
                    "gray",
                ),
                columns="3",
                spacing="4",
                width="100%",
            ),
            align_items="start",
            spacing="3",
            width="100%",
        ),
        width="100%",
    )

def _extra_metrics_section() -> rx.Component:
    return rx.vstack(
        rx.grid(
            rx.card(
                rx.vstack(
                    rx.hstack(rx.text("🧵", size="5"), rx.heading("Textile", size="4"), spacing="2"),
                    rx.divider(),
                    rx.text(f"• Реализовано проектов: {IndexState.projects_implemented}"),
                    rx.text(f"• Готовых изделий: {IndexState.finished_products}"),
                    rx.text(f"• Расход материалов: {IndexState.material_consumption}"),
                    align_items="start",
                    spacing="1",
                ),
                width="100%",
            ),
            rx.card(
                rx.vstack(
                    rx.hstack(rx.text("🛠️", size="5"), rx.heading("Repair & DIY", size="4"), spacing="2"),
                    rx.divider(),
                    rx.text(f"• Всего проектов: {IndexState.repair_total}"),
                    rx.text(f"• Завершено: {IndexState.repair_completed} | В плане: {IndexState.repair_planning}"),
                    rx.text(f"• Аутсорс: {IndexState.repair_outsourced} ({IndexState.repair_outsource_share})"),
                    rx.text(f"• Утилизировано: {IndexState.repair_disposed}"),
                    align_items="start",
                    spacing="1",
                ),
                width="100%",
            ),
            rx.card(
                rx.vstack(
                    rx.hstack(rx.text("🌱", size="5"), rx.heading("Gardening", size="4"), spacing="2"),
                    rx.divider(),
                    rx.text(
                        f"• Растений: {IndexState.garden_total_flowers} "
                        f"(цветёт: {IndexState.garden_flowering}, семян: {IndexState.garden_seeds})"
                    ),
                    rx.text(
                        f"• Свободные ящики: "
                        f"{IndexState.garden_free_const_boxes} / "
                        f"{IndexState.garden_free_seedling_boxes} / "
                        f"{IndexState.garden_free_transplant_boxes}"
                    ),
                    rx.text(f"• Активные алерты: {IndexState.garden_active_alerts}"),
                    align_items="start",
                    spacing="1",
                ),
                width="100%",
            ),
            columns="3",
            spacing="4",
            width="100%",
        ),
        rx.card(
            rx.vstack(
                rx.hstack(
                    rx.text("♻️", size="5"),
                    rx.heading(f"Утилизация ({IndexState.recycling_period})", size="4"),
                    rx.spacer(),
                    rx.badge(f"Записей: {IndexState.recycling_records_count}", color_scheme="green"),
                    width="100%",
                    align="center",
                ),
                rx.cond(
                    IndexState.recycling_rows,
                    rx.table.root(
                        rx.table.header(
                            rx.table.row(
                                rx.table.column_header_cell("Дата"),
                                rx.table.column_header_cell("Ресурс"),
                                rx.table.column_header_cell("Количество"),
                                rx.table.column_header_cell("Пункт"),
                            ),
                        ),
                        rx.table.body(rx.foreach(IndexState.recycling_rows, _recycling_row)),
                        width="100%",
                    ),
                    rx.text("За текущий месяц записей утилизации нет.", size="2", color="gray"),
                ),
                spacing="2",
                width="100%",
            ),
            width="100%",
        ),
        spacing="4",
        width="100%",
    )

def metrics_dashboard() -> rx.Component:
    return rx.vstack(
        _digital_primary_card(),
        rx.cond(IndexState.show_extra_metrics, _extra_metrics_section()),
        spacing="4",
        width="100%",
    )
