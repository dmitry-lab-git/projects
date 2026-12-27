import reflex as rx
from pwa.models.pre_staging import PreStagingItemDTO


class PreStagingFormBase(rx.State):
    is_loading: bool = False
    error_message: str = ""

    items: list[PreStagingItemDTO] = []
    selected_id: str = ""

    pipeline_mode: str = "template"
    manual_step_idx: int = 0

    transaction_name: str = ""
    amount: str = ""
    operation_date: str = ""
    operation_time: str = ""
    currency_id: str = ""
    type_id: str = ""
    entity_id: str = ""
    category_id: str = ""
    responsible_id: str = ""
    contragent_from_id: str = ""
    contragent_to_id: str = ""
    account_id: str = ""
    raw_notes: str = ""
    ai_suggestions_raw: dict = {}

    is_split_modal_open: bool = False
    is_delete_modal_open: bool = False
    delete_reason: str = ""
    delete_error_message: str = ""
    split_error_message: str = ""
    split_base_amount: str = ""
    split_form_diff_warning: str = ""
    split_transaction_name: str = ""
    split_amount: str = ""
    split_currency_id: str = ""
    split_type_id: str = ""
    split_entity_id: str = ""
    split_category_id: str = ""
    split_responsible_id: str = ""
    split_contragent_from_id: str = ""
    split_contragent_to_id: str = ""
    split_account_id: str = ""

    selected_template_id: str = ""
    templates_data: list[dict] = []
    template_options: list[tuple[str, str]] = []

    filtered_contragents: list[tuple[str, str]] = []
    filtered_categories: list[tuple[str, str]] = []
    filtered_entities: list[tuple[str, str]] = []
    filtered_accounts: list[tuple[str, str]] = []
    filtered_types: list[tuple[str, str]] = []
    filtered_currencies: list[tuple[str, str]] = []
    filtered_responsibles: list[tuple[str, str]] = []

    @rx.event
    def set_pipeline_mode(self, mode: str | list[str]):
        val = mode[0] if isinstance(mode, list) and mode else str(mode or "template")
        self.pipeline_mode = val
        self.manual_step_idx = 0

    @rx.event
    def set_transaction_name(self, v: str): self.transaction_name = v
    @rx.event
    def set_amount(self, v: str): self.amount = v
    @rx.event
    def set_operation_date(self, v: str): self.operation_date = v
    @rx.event
    def set_operation_time(self, v: str): self.operation_time = v
    @rx.event
    def set_currency_id(self, v: str): self.currency_id = str(v) if v else ""
    @rx.event
    def set_type_id(self, v: str): self.type_id = str(v) if v else ""
    @rx.event
    def set_entity_id(self, v: str): self.entity_id = str(v) if v else ""
    @rx.event
    def set_category_id(self, v: str): self.category_id = str(v) if v else ""
    @rx.event
    def set_responsible_id(self, v: str): self.responsible_id = str(v) if v else ""
    @rx.event
    def set_contragent_from_id(self, v: str): self.contragent_from_id = str(v) if v else ""
    @rx.event
    def set_contragent_to_id(self, v: str): self.contragent_to_id = str(v) if v else ""
    @rx.event
    def set_account_id(self, v: str): self.account_id = str(v) if v else ""

    @rx.event
    def set_split_transaction_name(self, v: str): self.split_transaction_name = v
    @rx.event
    def set_split_amount(self, v: str): self.split_amount = v
    @rx.event
    def set_split_currency_id(self, v: str): self.split_currency_id = str(v) if v else ""
    @rx.event
    def set_split_type_id(self, v: str): self.split_type_id = str(v) if v else ""
    @rx.event
    def set_split_entity_id(self, v: str): self.split_entity_id = str(v) if v else ""
    @rx.event
    def set_split_category_id(self, v: str): self.split_category_id = str(v) if v else ""
    @rx.event
    def set_split_responsible_id(self, v: str): self.split_responsible_id = str(v) if v else ""
    @rx.event
    def set_split_contragent_from_id(self, v: str): self.split_contragent_from_id = str(v) if v else ""
    @rx.event
    def set_split_contragent_to_id(self, v: str): self.split_contragent_to_id = str(v) if v else ""
    @rx.event
    def set_split_account_id(self, v: str): self.split_account_id = str(v) if v else ""
    @rx.event
    def set_delete_reason(self, v: str): self.delete_reason = v
