import reflex as rx
from pwa.models.pre_staging import AiSuggestionOption
from pwa.state.pre_staging import PreStagingState


def dict_select(label: str, options: list, value, on_change, placeholder: str) -> rx.Component:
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


def _ai_suggestion_chip(opt: AiSuggestionOption) -> rx.Component:
    return rx.button(
        rx.hstack(
            rx.icon(tag="sparkles", size=14),
            rx.text(f"{opt.name} ({opt.confidence_pct}%)", size="1"),
            spacing="1",
            align="center",
        ),
        variant="soft",
        color_scheme="blue",
        size="1",
        cursor="pointer",
        title=opt.reason,
        on_click=lambda: PreStagingState.apply_ai_suggestion(opt.id),
    )


def manual_step_wizard() -> rx.Component:
    """Ветка 2.2: пошаговый выбор только по незаполненным полям с подсказками AI."""
    key = PreStagingState.current_manual_field_key
    return rx.card(
        rx.vstack(
            rx.hstack(
                rx.badge(PreStagingState.current_manual_field_label, color_scheme="indigo", size="2"),
                rx.spacer(),
                rx.button(
                    "Следующее поле →",
                    size="1",
                    variant="ghost",
                    on_click=PreStagingState.next_manual_step,
                ),
                width="100%",
                align="center",
            ),
            rx.cond(
                PreStagingState.current_ai_suggestions,
                rx.hstack(
                    rx.text("Подсказки AI:", size="1", weight="bold", color="gray"),
                    rx.foreach(PreStagingState.current_ai_suggestions, _ai_suggestion_chip),
                    wrap="wrap",
                    spacing="2",
                    align="center",
                    width="100%",
                ),
            ),
            rx.match(
                key,
                ("account_id", dict_select("Название счета:", PreStagingState.filtered_accounts, PreStagingState.account_id, PreStagingState.set_account_id, "Выберите счет...")),
                ("contragent_to_id", dict_select("Контрагент акцептор:", PreStagingState.filtered_contragents, PreStagingState.contragent_to_id, PreStagingState.set_contragent_to_id, "Выберите контрагента...")),
                ("entity_id", dict_select("Направленность операции:", PreStagingState.filtered_entities, PreStagingState.entity_id, PreStagingState.set_entity_id, "Выберите направленность...")),
                ("category_id", dict_select("Категория:", PreStagingState.filtered_categories, PreStagingState.category_id, PreStagingState.set_category_id, "Выберите категорию...")),
                ("contragent_from_id", dict_select("Контрагент донор:", PreStagingState.filtered_contragents, PreStagingState.contragent_from_id, PreStagingState.set_contragent_from_id, "Выберите контрагента...")),
                ("type_id", dict_select("Тип операции:", PreStagingState.filtered_types, PreStagingState.type_id, PreStagingState.set_type_id, "Выберите тип операции...")),
                ("responsible_id", dict_select("Ответственный:", PreStagingState.filtered_responsibles, PreStagingState.responsible_id, PreStagingState.set_responsible_id, "Выберите ответственного...")),
                ("currency_id", dict_select("Валюта:", PreStagingState.filtered_currencies, PreStagingState.currency_id, PreStagingState.set_currency_id, "Выберите валюту...")),
                rx.callout("Все обязательные поля заполнены! Проверьте итог ниже и утвердите.", icon="check", color_scheme="green"),
            ),
            spacing="3",
            width="100%",
        ),
        variant="surface",
        width="100%",
    )


def final_fields_form() -> rx.Component:
    """Итоговые поля транзакции перед отправкой в audit.staging_transactions."""
    return rx.vstack(
        rx.text("Название операции:", size="2", weight="bold"),
        rx.input(value=PreStagingState.transaction_name, on_change=PreStagingState.set_transaction_name, width="100%"),
        rx.hstack(
            rx.vstack(
                rx.text("Сумма:", size="2", weight="bold"),
                rx.input(value=PreStagingState.amount, on_change=PreStagingState.set_amount, width="100%"),
                flex="1",
            ),
            rx.vstack(
                rx.text("Дата:", size="2", weight="bold"),
                rx.input(type="date", value=PreStagingState.operation_date, on_change=PreStagingState.set_operation_date, width="100%"),
                flex="1",
            ),
            rx.vstack(
                rx.text("Время:", size="2", weight="bold"),
                rx.input(type="time", value=PreStagingState.operation_time, on_change=PreStagingState.set_operation_time, width="100%"),
                flex="1",
            ),
            width="100%",
            spacing="2",
        ),
        dict_select("Валюта:", PreStagingState.filtered_currencies, PreStagingState.currency_id, PreStagingState.set_currency_id, "Выберите валюту..."),
        dict_select("Ответственный:", PreStagingState.filtered_responsibles, PreStagingState.responsible_id, PreStagingState.set_responsible_id, "Выберите ответственного..."),
        dict_select("Контрагент донор:", PreStagingState.filtered_contragents, PreStagingState.contragent_from_id, PreStagingState.set_contragent_from_id, "Выберите контрагента..."),
        dict_select("Контрагент акцептор:", PreStagingState.filtered_contragents, PreStagingState.contragent_to_id, PreStagingState.set_contragent_to_id, "Выберите контрагента..."),
        dict_select("Категория:", PreStagingState.filtered_categories, PreStagingState.category_id, PreStagingState.set_category_id, "Выберите категорию..."),
        dict_select("Тип операции:", PreStagingState.filtered_types, PreStagingState.type_id, PreStagingState.set_type_id, "Выберите тип операции..."),
        dict_select("Название счета:", PreStagingState.filtered_accounts, PreStagingState.account_id, PreStagingState.set_account_id, "Выберите счет..."),
        dict_select("Направленность операции:", PreStagingState.filtered_entities, PreStagingState.entity_id, PreStagingState.set_entity_id, "Выберите направленность..."),
        spacing="3",
        width="100%",
    )