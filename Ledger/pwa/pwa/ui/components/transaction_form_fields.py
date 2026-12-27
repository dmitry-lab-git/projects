import reflex as rx
from pwa.state.main_state import State
from pwa.state.transaction_templates import TransactionTemplateState

def _dict_select(label: str, options, value, on_change, placeholder: str) -> rx.Component:
    return rx.vstack(
        rx.text(label, size="2", weight="bold"),
        rx.select.root(
            rx.select.trigger(placeholder=placeholder, width="100%"),
            rx.select.content(
                rx.foreach(
                    options,
                    lambda item: rx.select.item(item[1], value=item[0]),
                ),
            ),
            value=value,
            on_change=on_change,
            width="100%",
        ),
        spacing="1",
        width="100%",
    )

def new_tx_form_fields() -> rx.Component:
    return rx.vstack(
        rx.grid(
            rx.vstack(
                rx.text("Название операции:", size="2", weight="bold"),
                rx.input(
                    placeholder="Введите название",
                    name="transaction_name",
                    value=TransactionTemplateState.transaction_name,
                    on_change=TransactionTemplateState.set_transaction_name,
                    width="100%",
                ),
                spacing="1",
                width="100%",
            ),
            rx.vstack(
                rx.text("Сумма операции:", size="2", weight="bold"),
                rx.input(
                    placeholder="0.00",
                    name="amount",
                    required=True,
                    type="text",
                    pattern=r"^-?[0-9]+([.,][0-9]{1,2})?$",
                    value=TransactionTemplateState.amount,
                    on_change=TransactionTemplateState.set_amount,
                    width="100%",
                ),
                spacing="1",
                width="100%",
            ),
            rx.hstack(
                rx.vstack(
                    rx.text("Дата операции:", size="2", weight="bold"),
                    rx.input(
                        type="date",
                        name="operation_date",
                        value=TransactionTemplateState.operation_date,
                        on_change=TransactionTemplateState.set_operation_date,
                        disabled=TransactionTemplateState.use_current_date,
                        width="100%",
                    ),
                    spacing="1",
                    flex="1",
                ),
                rx.hstack(
                    rx.checkbox(
                        checked=TransactionTemplateState.use_current_date,
                        on_change=TransactionTemplateState.toggle_current_date,
                    ),
                    rx.text("Текущая", size="2"),
                    align="center",
                    padding_top="1.4rem",
                ),
                align="center",
                width="100%",
            ),
            rx.hstack(
                rx.vstack(
                    rx.text("Время операции:", size="2", weight="bold"),
                    rx.input(
                        type="time",
                        step="60",
                        name="operation_time",
                        value=TransactionTemplateState.operation_time,
                        on_change=TransactionTemplateState.set_operation_time,
                        disabled=TransactionTemplateState.use_current_time,
                        width="100%",
                    ),
                    spacing="1",
                    flex="1",
                ),
                rx.hstack(
                    rx.checkbox(
                        checked=TransactionTemplateState.use_current_time,
                        on_change=TransactionTemplateState.toggle_current_time,
                    ),
                    rx.text("Текущее", size="2"),
                    align="center",
                    padding_top="1.4rem",
                ),
                align="center",
                width="100%",
            ),
            _dict_select(
                "Валюта:",
                TransactionTemplateState.filtered_currencies,
                TransactionTemplateState.currency_id,
                TransactionTemplateState.set_currency_id,
                "Выберите валюту...",
            ),
            _dict_select(
                "Ответственный:",
                TransactionTemplateState.filtered_responsibles,
                TransactionTemplateState.responsible_id,
                TransactionTemplateState.set_responsible_id,
                "Выберите ответственного...",
            ),
            _dict_select(
                "Контрагент донор:",
                TransactionTemplateState.filtered_contragents,
                TransactionTemplateState.contragent_from_id,
                TransactionTemplateState.set_contragent_from_id,
                "Выберите контрагента...",
            ),
            _dict_select(
                "Контрагент акцептор:",
                TransactionTemplateState.filtered_contragents,
                TransactionTemplateState.contragent_to_id,
                TransactionTemplateState.set_contragent_to_id,
                "Выберите контрагента...",
            ),
            _dict_select(
                "Категория:",
                TransactionTemplateState.filtered_categories,
                TransactionTemplateState.category_id,
                TransactionTemplateState.set_category_id,
                "Выберите категорию...",
            ),
            _dict_select(
                "Тип операции:",
                TransactionTemplateState.filtered_types,
                TransactionTemplateState.type_id,
                TransactionTemplateState.set_type_id,
                "Выберите тип операции...",
            ),
            _dict_select(
                "Название счета:",
                TransactionTemplateState.filtered_accounts,
                TransactionTemplateState.account_id,
                TransactionTemplateState.set_account_id,
                "Выберите счет...",
            ),
            _dict_select(
                "Направленность операции:",
                TransactionTemplateState.filtered_entities,
                TransactionTemplateState.entity_id,
                TransactionTemplateState.set_entity_id,
                "Выберите направленность...",
            ),
            columns="2",
            spacing="3",
            width="100%",
        ),
        rx.hstack(
            rx.button("Записать в базу данных", type="submit", color_scheme="blue", flex="1"),
            rx.button(
                "Создать шаблон",
                type="button",
                color_scheme="green",
                on_click=TransactionTemplateState.create_template,
                flex="1",
            ),
            width="100%",
            spacing="3",
            padding_top="0.5rem",
        ),
        spacing="3",
        width="100%",
    )

def unposted_staging_section() -> rx.Component:
    return rx.card(
        rx.vstack(
            rx.hstack(
                rx.heading(
                    rx.cond(
                        State.unposted_count > 0,
                        "Не опубликованные транзакции таблицы Staging",
                        "Все транзакции опубликованы",
                    ),
                    size="4",
                ),
                rx.spacer(),
                rx.badge(f"В очереди: {State.unposted_count}", color_scheme="amber"),
                rx.icon_button(
                    rx.icon(tag="refresh-cw"),
                    on_click=State.refresh_staging_transactions,
                    type="button",
                    variant="soft",
                    color_scheme="gray",
                    size="2",
                    cursor="pointer",
                ),
                width="100%",
                align="center",
            ),
            rx.cond(
                State.unposted_count > 0,
                rx.table.root(
                    rx.table.header(
                        rx.table.row(
                            rx.table.column_header_cell("UUID"),
                            rx.table.column_header_cell("Название"),
                            rx.table.column_header_cell("Код"),
                            rx.table.column_header_cell("Дата"),
                            rx.table.column_header_cell("Время"),
                            rx.table.column_header_cell("Сумма"),
                            rx.table.column_header_cell("Статус"),
                        ),
                    ),
                    rx.table.body(
                        rx.foreach(
                            State.unposted_staging_transactions,
                            lambda tx: rx.table.row(
                                rx.table.cell(tx["id"]),
                                rx.table.cell(tx["transaction_name"]),
                                rx.table.cell(tx["code"]),
                                rx.table.cell(tx["operation_date"]),
                                rx.table.cell(tx["operation_time"]),
                                rx.table.cell(tx["amount"]),
                                rx.table.cell(tx["status_name"]),
                            ),
                        ),
                    ),
                    width="100%",
                ),
                rx.text("Все транзакции опубликованы", color="green", weight="bold"),
            ),
            spacing="3",
            width="100%",
        ),
        width="100%",
    )
