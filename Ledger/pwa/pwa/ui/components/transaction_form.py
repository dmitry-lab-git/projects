import reflex as rx
from pwa.state.main_state import State
from pwa.state.transaction_templates import TransactionTemplateState
from pwa.ui.components.transaction_form_fields import (
    new_tx_form_fields,
    unposted_staging_section,
)


@rx.page(
    route="/new-transaction",
    on_load=[State.on_load, TransactionTemplateState.load_templates],
)
def add_transaction_page() -> rx.Component:
    return rx.container(
        rx.vstack(
            rx.hstack(
                rx.vstack(
                    rx.link("← Назад в меню", href="/"),
                    rx.heading("Реестр транзакций", size="6"),
                    align_items="start",
                    spacing="1",
                ),
                rx.spacer(),
                rx.button(
                    rx.icon(tag="refresh-cw"),
                    "Обновить справочники",
                    on_click=[
                        TransactionTemplateState.load_templates,
                        State.refresh_staging_transactions,
                    ],
                    color_scheme="gray",
                    variant="soft",
                    size="2",
                    cursor="pointer",
                ),
                width="100%",
                align="center",
            ),
            rx.card(
                rx.vstack(
                    rx.hstack(
                        rx.heading("Новая операция", size="4"),
                        rx.spacer(),
                        rx.box(
                            rx.select.root(
                                rx.select.trigger(
                                    placeholder="Выбрать шаблон для автозаполнения...",
                                    width="100%",
                                ),
                                rx.select.content(
                                    rx.foreach(
                                        TransactionTemplateState.template_options,
                                        lambda item: rx.select.item(item[1], value=item[0]),
                                    ),
                                ),
                                value=TransactionTemplateState.selected_template_id,
                                on_change=TransactionTemplateState.select_template,
                                width="100%",
                            ),
                            width="420px",
                            max_width="100%",
                        ),
                        width="100%",
                        align="center",
                        wrap="wrap",
                        spacing="2",
                    ),
                    rx.divider(),
                    rx.form.root(
                        new_tx_form_fields(),
                        on_submit=TransactionTemplateState.create_staging_transaction,
                        reset_on_submit=False,
                        width="100%",
                    ),
                    spacing="3",
                    width="100%",
                ),
                width="100%",
            ),
            unposted_staging_section(),
            spacing="4",
            padding_y="1.5rem",
            padding_x="2rem",
            padding_bottom="6rem",
            width="100%",
        ),
        rx.box(
            rx.hstack(
                rx.text(
                    "Последняя транзакция в transactions: " + State.last_transaction_info,
                    size="1",
                    weight="bold",
                ),
                rx.divider(orientation="vertical", size="1"),
                rx.text(
                    "Неопубликованных в staging: " + State.unposted_count.to_string(),
                    size="1",
                ),
                spacing="3",
                align="center",
            ),
            position="fixed",
            bottom="1rem",
            left="50%",
            transform="translateX(-50%)",
            bg="white",
            border="1px solid #e2e8f0",
            box_shadow="lg",
            padding="0.65rem 1.25rem",
            border_radius="md",
            z_index="1000",
            max_width="90vw",
        ),
        max_width="1280px",
        width="100%",
        margin_x="auto",
    )
