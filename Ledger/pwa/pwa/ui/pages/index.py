import reflex as rx
from pwa.state.index_dashboard import IndexState
from pwa.ui.components.index_metrics_cards import metrics_dashboard

def _module_card(title: str, buttons: list[rx.Component]) -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.heading(title, size="4"),
            rx.hstack(*buttons, spacing="2", wrap="wrap", width="100%"),
            align_items="start",
            spacing="3",
            width="100%",
        ),
        width="100%",
    )

def _navigation_grid() -> rx.Component:
    ledger_buttons = [
        rx.link(rx.button("Новая транзакция", variant="outline"), href="/new-transaction"),
        rx.link(rx.button("Дообработка чеков", variant="outline"), href="/pre-staging"),
        rx.link(rx.button("Аудит и проведение (Staging)", variant="outline"), href="/staging-audit"),
        rx.link(rx.button("Сверка снимков и счетов", variant="outline"), href="/snapshots-audit"),
        rx.link(rx.button("Справочники", variant="outline"), href="/dictionaries"),
        rx.link(rx.button("Снимки баланса", variant="outline"), href="/snapshots"),
        rx.link(rx.button("Активные счета", variant="outline"), href="/active-accounts"),
        rx.link(rx.button("Шаблоны транзакций", variant="outline"), href="/transaction-templates"),
        rx.link(rx.button("Сводка по параметрам", variant="outline"), href="/summary-report"),
    ]
    household_buttons = [
        rx.link(rx.button("Утилизация отходов", variant="outline"), href="/infrastructure"),
        rx.link(
            rx.button("⏱️ Учет рабочего времени", variant="outline", color_scheme="grass"),
            href="/time-tracker",
        ),
    ]
    medicine_buttons = [
        rx.link(
            rx.button("Управление медициной", variant="outline", color_scheme="blue"),
            href="/medicine",
        ),
        rx.link(
            rx.button("📊 Анализ приема БАДов", variant="outline", color_scheme="blue"),
            href="/medicine-report",
        ),
    ]
    projects_buttons = [
        rx.link(rx.button("Реестр проектов (Cross-DB)", variant="outline"), href="/projects"),
    ]
    return rx.vstack(
        _module_card("Финансы (Ledger)", ledger_buttons),
        rx.grid(
            _module_card("Быт (Household)", household_buttons),
            _module_card("Здоровье (Medicine)", medicine_buttons),
            _module_card("Проекты (Projects)", projects_buttons),
            columns="3",
            spacing="4",
            width="100%",
        ),
        spacing="4",
        width="100%",
    )

@rx.page(route="/", on_load=IndexState.load_cached_metrics)
def index() -> rx.Component:
    return rx.container(
        rx.vstack(
            rx.hstack(
                rx.vstack(
                    rx.heading("Ledger Hub", size="6"),
                    rx.hstack(
                        rx.badge(
                            f"{IndexState.version_ver} · {IndexState.version_uvr}",
                            color_scheme="gray",
                            variant="soft",
                            size="1",
                        ),
                        rx.cond(
                            IndexState.version_date != "",
                            rx.text(IndexState.version_date, size="1", color_scheme="gray"),
                        ),
                        spacing="2",
                        align="center",
                    ),
                    align_items="start",
                    spacing="1",
                ),
                rx.spacer(),
                rx.vstack(
                    rx.hstack(
                        rx.button(
                            rx.cond(IndexState.show_extra_metrics, "Скрыть подробности", "Подробнее"),
                            variant="soft",
                            color_scheme="gray",
                            size="2",
                            on_click=IndexState.toggle_extra_metrics,
                            cursor="pointer",
                        ),
                        rx.button(
                            "🔄 Обновить Hub",
                            loading=IndexState.is_loading,
                            on_click=IndexState.trigger_manual_update,
                            variant="soft",
                            color_scheme="indigo",
                            size="2",
                            cursor="pointer",
                        ),
                        spacing="2",
                        align="center",
                    ),
                    rx.text(
                        f"Синхронизировано: {IndexState.last_updated}",
                        size="1",
                        color_scheme="gray",
                    ),
                    align_items="end",
                    spacing="1",
                ),
                width="100%",
                align_items="center",
            ),
            metrics_dashboard(),
            _navigation_grid(),
            align_items="start",
            padding_y="1.5rem",
            padding_x="2rem",
            spacing="4",
            width="100%",
        ),
        max_width="1280px",
        width="100%",
        margin_x="auto",
    )
