import reflex as rx
from pwa.models.pre_staging import PreStagingItemDTO
from pwa.state.pre_staging import PreStagingState
from pwa.ui.components.pre_staging_wizard import manual_step_wizard, final_fields_form
from pwa.ui.components.pre_staging_split_modal import split_transaction_modal

def _queue_row(item: PreStagingItemDTO) -> rx.Component:
    is_selected = PreStagingState.selected_id == item.id
    return rx.table.row(
        rx.table.cell(
            rx.button(
                rx.cond(is_selected, "В работе", "Выбрать"),
                size="1",
                variant=rx.cond(is_selected, "soft", "outline"),
                color_scheme=rx.cond(is_selected, "indigo", "gray"),
                white_space="nowrap",
                on_click=lambda: PreStagingState.select_item(item.id),
                cursor="pointer",
            )
        ),
        rx.table.cell(item.operation_date, white_space="nowrap"),
        rx.table.cell(item.transaction_name),
        rx.table.cell(item.amount, white_space="nowrap"),
        rx.table.cell(
            rx.badge(
                f"Полей: {item.missing_count}",
                color_scheme="amber",
                variant="soft",
                white_space="nowrap",
            )
        ),
    )

def _queue_card() -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.hstack(
                rx.heading("Очередь чеков (IMPORTED)", size="4"),
                rx.spacer(),
                rx.badge(f"В очереди: {PreStagingState.queue_count}", color_scheme="blue"),
                width="100%",
                align="center",
            ),
            rx.cond(
                PreStagingState.is_loading,
                rx.text("Загрузка очереди...", size="2", color="gray"),
                rx.cond(
                    PreStagingState.items,
                    rx.box(
                        rx.table.root(
                            rx.table.header(
                                rx.table.row(
                                    rx.table.column_header_cell("Выбор"),
                                    rx.table.column_header_cell("Дата"),
                                    rx.table.column_header_cell("Название"),
                                    rx.table.column_header_cell("Сумма"),
                                    rx.table.column_header_cell("Осталось"),
                                ),
                            ),
                            rx.table.body(rx.foreach(PreStagingState.items, _queue_row)),
                            width="100%",
                        ),
                        width="100%",
                        overflow_x="auto",
                    ),
                    rx.text("Все чеки дообработаны и переданы в Staging.", color="green", weight="bold"),
                ),
            ),
            spacing="3",
            width="100%",
        ),
        width="100%",
        padding="1.25em",
    )

def _editor_card() -> rx.Component:
    return rx.cond(
        PreStagingState.has_selected_item,
        rx.card(
            rx.vstack(
                rx.heading("Дозаполнение выбранного чека", size="4"),
                rx.cond(
                    PreStagingState.raw_notes != "",
                    rx.callout(PreStagingState.raw_notes, icon="file-text", color_scheme="gray", size="1"),
                ),
                rx.segmented_control.root(
                    rx.segmented_control.item("1. По шаблону", value="template"),
                    rx.segmented_control.item("2. Ручное пошаговое", value="manual"),
                    value=PreStagingState.pipeline_mode,
                    on_change=PreStagingState.set_pipeline_mode,
                    width="100%",
                ),
                rx.cond(
                    PreStagingState.pipeline_mode == "template",
                    rx.vstack(
                        rx.text("Выбрать шаблон для дозаполнения пустых полей:", size="2", weight="bold"),
                        rx.select.root(
                            rx.select.trigger(placeholder="Выберите шаблон...", width="100%"),
                            rx.select.content(
                                rx.foreach(
                                    PreStagingState.template_options,
                                    lambda item: rx.select.item(item[1], value=item[0]),
                                ),
                            ),
                            value=PreStagingState.selected_template_id,
                            on_change=PreStagingState.apply_template,
                            width="100%",
                        ),
                        spacing="1",
                        width="100%",
                    ),
                    manual_step_wizard(),
                ),
                rx.divider(margin_y="0.25em"),
                rx.heading("Проверка и утверждение", size="4"),
                final_fields_form(),
                split_transaction_modal(),
                rx.button(
                    "Утвердить и отправить в Staging",
                    color_scheme="green",
                    size="3",
                    width="100%",
                    disabled=~PreStagingState.is_ready_to_approve,
                    on_click=PreStagingState.approve_and_publish,
                    cursor="pointer",
                ),
                spacing="3",
                width="100%",
            ),
            width="100%",
            padding="1.25em",
        ),
        rx.card(
            rx.text("Выберите чек в очереди выше для доработки.", size="2", color="gray"),
            width="100%",
            padding="1.25em",
        ),
    )

@rx.page(route="/pre-staging", on_load=PreStagingState.load_page_data)
def pre_staging_page() -> rx.Component:
    return rx.container(
        rx.vstack(
            rx.hstack(
                rx.vstack(
                    rx.link("← Назад в меню", href="/"),
                    rx.heading("Дообработка чеков (Pre-Staging)", size="6"),
                    align_items="start",
                    spacing="1",
                ),
                rx.spacer(),
                rx.button(
                    rx.icon(tag="refresh-cw"),
                    "Обновить очередь",
                    on_click=PreStagingState.load_page_data,
                    color_scheme="gray",
                    variant="soft",
                    size="2",
                    cursor="pointer",
                ),
                width="100%",
                align="center",
            ),
            rx.vstack(
                _queue_card(),
                _editor_card(),
                spacing="4",
                width="100%",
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
