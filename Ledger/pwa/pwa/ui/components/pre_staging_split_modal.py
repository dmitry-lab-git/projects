import reflex as rx
from pwa.state.pre_staging import PreStagingState
from pwa.ui.components.pre_staging_wizard import dict_select

def split_transaction_modal() -> rx.Component:
    return rx.fragment(
        rx.vstack(
            rx.hstack(
                rx.button(
                    "Разделить (оплата с 2 счетов)",
                    variant="soft",
                    color_scheme="amber",
                    size="2",
                    flex="1",
                    disabled=~PreStagingState.has_selected_item,
                    on_click=PreStagingState.open_split_modal,
                    cursor="pointer",
                ),
                rx.button(
                    "Удалить из очереди",
                    variant="soft",
                    color_scheme="red",
                    size="2",
                    disabled=~PreStagingState.has_selected_item,
                    on_click=PreStagingState.open_delete_modal,
                    cursor="pointer",
                ),
                spacing="2",
                width="100%",
            ),
            rx.text(
                "Сумму выше не уменьшайте — остаток пересчитается автоматически при разделении.",
                size="1",
                color="gray",
            ),
            spacing="1",
            width="100%",
        ),
        rx.dialog.root(
            rx.dialog.content(
                rx.dialog.title("Сплит транзакции"),
                rx.dialog.description(
                    f"Исходная сумма в БД: {PreStagingState.split_base_amount} → "
                    f"часть 1: {PreStagingState.split_parent_remaining} + "
                    f"часть 2: {PreStagingState.split_amount}"
                ),
                rx.vstack(
                    rx.cond(
                        PreStagingState.split_form_diff_warning != "",
                        rx.callout(
                            PreStagingState.split_form_diff_warning,
                            icon="triangle-alert",
                            color_scheme="amber",
                            size="1",
                            width="100%",
                        ),
                    ),
                    rx.vstack(
                        rx.text("Название производной транзакции:", size="2", weight="bold"),
                        rx.input(
                            value=PreStagingState.split_transaction_name,
                            on_change=PreStagingState.set_split_transaction_name,
                            width="100%",
                        ),
                        spacing="1",
                        width="100%",
                    ),
                    rx.vstack(
                        rx.text("Сумма со второго счёта:", size="2", weight="bold"),
                        rx.input(
                            placeholder="Например, 1446.00",
                            value=PreStagingState.split_amount,
                            on_change=PreStagingState.set_split_amount,
                            width="100%",
                        ),
                        spacing="1",
                        width="100%",
                    ),
                    dict_select(
                        "Второй счёт:",
                        PreStagingState.filtered_accounts,
                        PreStagingState.split_account_id,
                        PreStagingState.set_split_account_id,
                        "Выберите второй счёт...",
                    ),
                    dict_select(
                        "Направленность операции:",
                        PreStagingState.filtered_entities,
                        PreStagingState.split_entity_id,
                        PreStagingState.set_split_entity_id,
                        "Выберите направленность...",
                    ),
                    dict_select(
                        "Категория:",
                        PreStagingState.filtered_categories,
                        PreStagingState.split_category_id,
                        PreStagingState.set_split_category_id,
                        "Выберите категорию...",
                    ),
                    dict_select(
                        "Контрагент донор:",
                        PreStagingState.filtered_contragents,
                        PreStagingState.split_contragent_from_id,
                        PreStagingState.set_split_contragent_from_id,
                        "Выберите контрагента...",
                    ),
                    dict_select(
                        "Контрагент акцептор:",
                        PreStagingState.filtered_contragents,
                        PreStagingState.split_contragent_to_id,
                        PreStagingState.set_split_contragent_to_id,
                        "Выберите контрагента...",
                    ),
                    dict_select(
                        "Тип операции:",
                        PreStagingState.filtered_types,
                        PreStagingState.split_type_id,
                        PreStagingState.set_split_type_id,
                        "Выберите тип операции...",
                    ),
                    dict_select(
                        "Валюта:",
                        PreStagingState.filtered_currencies,
                        PreStagingState.split_currency_id,
                        PreStagingState.set_split_currency_id,
                        "Выберите валюту...",
                    ),
                    dict_select(
                        "Ответственный:",
                        PreStagingState.filtered_responsibles,
                        PreStagingState.split_responsible_id,
                        PreStagingState.set_split_responsible_id,
                        "Выберите ответственного...",
                    ),
                    rx.cond(
                        PreStagingState.split_error_message != "",
                        rx.text(PreStagingState.split_error_message, color="red", size="2"),
                    ),
                    rx.hstack(
                        rx.button(
                            "Отмена",
                            variant="outline",
                            color_scheme="gray",
                            on_click=PreStagingState.close_split_modal,
                            cursor="pointer",
                        ),
                        rx.button(
                            "Создать производную",
                            color_scheme="amber",
                            on_click=PreStagingState.confirm_split,
                            cursor="pointer",
                        ),
                        justify="end",
                        spacing="2",
                        width="100%",
                    ),
                    spacing="3",
                    width="100%",
                ),
                max_width="520px",
                max_height="85vh",
                overflow_y="auto",
            ),
            open=PreStagingState.is_split_modal_open,
        ),
        rx.alert_dialog.root(
            rx.alert_dialog.content(
                rx.alert_dialog.title("Скрыть запись из очереди?"),
                rx.alert_dialog.description(
                    f"Запись «{PreStagingState.transaction_name}» "
                    f"({PreStagingState.amount}) останется в "
                    "processing.pre_staging_transactions с меткой архива, датой и причиной."
                ),
                rx.vstack(
                    rx.text("Причина скрытия (обязательно):", size="2", weight="bold"),
                    rx.input(
                        placeholder="Например, исправлено вручную в Staging",
                        value=PreStagingState.delete_reason,
                        on_change=PreStagingState.set_delete_reason,
                        width="100%",
                    ),
                    rx.cond(
                        PreStagingState.delete_error_message != "",
                        rx.text(PreStagingState.delete_error_message, color="red", size="2"),
                    ),
                    spacing="2",
                    margin_top="0.75rem",
                    width="100%",
                ),
                rx.hstack(
                    rx.button(
                        "Отмена",
                        variant="outline",
                        color_scheme="gray",
                        on_click=PreStagingState.close_delete_modal,
                        cursor="pointer",
                    ),
                    rx.button(
                        "Скрыть из очереди",
                        color_scheme="red",
                        disabled=PreStagingState.delete_reason.strip() == "",
                        on_click=PreStagingState.confirm_delete,
                        cursor="pointer",
                    ),
                    justify="end",
                    spacing="2",
                    margin_top="1rem",
                    width="100%",
                ),
                max_width="460px",
            ),
            open=PreStagingState.is_delete_modal_open,
        ),
    )
