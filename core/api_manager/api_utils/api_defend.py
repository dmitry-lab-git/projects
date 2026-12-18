import logging
import pathlib
import time

from api_manager import config
from api_manager.db_utils.db_utils import (
    analyze_historical_health,
    api_requests_log_check_health,
    check_system_overload,
    clear_timed_out_pending_requests,
    get_current_metrics,
    is_model_blocked,
)
from api_manager.exceptions import (
    ContentPolicyViolationError,
    ExceptionHandler,
    QuotaExhaustedError,
    QuotaExhaustedError,
    SecureAPIError,
)

current_active_transactions = 0


def block_model(conn, model_name, duration_seconds=1800):
    from api_manager.db_utils.db_utils import db_execute
    db_execute(conn, "BLOCK_MODEL_QUERY", (model_name, duration_seconds))


def reload_config():
    """Чтение настроек из settings.txt."""
    settings_path = pathlib.Path("settings.txt")
    if settings_path.exists():
        pass


class SystemHealthMonitor:
    def __init__(self, limit=10, window=60):
        self.events = []
        self.limit = limit
        self.window = window

    def register_event(self):
        now = time.time()
        self.events = [t for t in self.events if now - t < self.window]
        self.events.append(now)
        logging.info(f"[DEBUG] События: {len(self.events)}/{self.limit}")
        return len(self.events) <= self.limit


local_storm_monitor = SystemHealthMonitor(limit=10, window=60)


def validate_system_state(conn, client, model_name, prompt_text, file_path=None, target_name="technical"):
    """
    Финальный оркестратор: превентивная проверка состояния системы перед API-вызовом.
    При недоступности или исчерпании лимита выбранной модели автоматически подбирает следующую из пула.
    """
    from api_manager.api_utils.api_utils import check_actual_model, get_google_quota_reset_timestamp
    from api_manager.api_utils.media_manager import get_file_part

    # 0. Предварительный выбор доступной модели
    if model_name not in config.ALLOWED_MODELS or is_model_blocked(conn, model_name):
        logging.warning(f"Модель {model_name} не в списке ALLOWED_MODELS или заблокирована. Подбор активной модели...")
        model_name = check_actual_model(conn, target_name=target_name, preferred_model=model_name)

    # 1. Подсчёт токенов промпта и файла
    prompt_tokens = client.models.count_tokens(model=model_name, contents=[prompt_text])
    print(f"[DEBUG] Промпт: {prompt_tokens.total_tokens} токенов")

    file_tokens_count = 0
    contents = [prompt_text]
    file_meta = None

    if file_path:
        file_part = get_file_part(file_path)
        print(f"[DEBUG] Тип file_part: {type(file_part)}")
        if hasattr(file_part, "inline_data"):
            print(f"[DEBUG] MIME: {file_part.inline_data.mime_type}, Размер данных: {len(file_part.inline_data.data)} байт")
        contents.append(file_part)

        file_tokens = client.models.count_tokens(model=model_name, contents=[file_part])
        file_tokens_count = file_tokens.total_tokens
        print(f"[DEBUG] Файл ({file_path}): {file_tokens_count} токенов")
        time.sleep(1)

    input_tokens = prompt_tokens.total_tokens + file_tokens_count
    print(f"[DEBUG] Итого: {input_tokens} токенов")
    time.sleep(1)

    if config.DEFAULT_MAX_PROMPT_WEIGHT and input_tokens > config.DEFAULT_MAX_PROMPT_WEIGHT:
        raise ValueError(f"Отказ: Промпт слишком тяжелый ({input_tokens} токенов)")

    # 2. Локальный детектор шторма
    while api_requests_log_check_health(conn, max_requests=3):
        print("Лимит превышен. Ожидание 30 секунд...")
        time.sleep(30)

    if not local_storm_monitor.register_event():
        raise RuntimeError("Блокировка: Локальный детектор обнаружил шторм запросов")

    # 3. Санитарная очистка зомби-запросов
    clear_timed_out_pending_requests(conn)

    # 4. Защита базы данных
    if check_system_overload(conn, threshold=100):
        wait_time = 10
        logging.warning(f"Высокая нагрузка на СУБД. Ожидание {wait_time} сек.")
        time.sleep(wait_time)

    # 5. Финальные проверки квот с автоматическим переключением модели при исчерпании RPD / TPM
    reset_time = get_google_quota_reset_timestamp()
    tried = set()

    while True:
        limits = config.MODEL_LIMITS.get(model_name, {})
        if (
            is_model_blocked(conn, model_name)
            or not analyze_historical_health(conn, model_name)
            or (limits.get("max_tpm", 0) > 0 and input_tokens >= limits.get("max_tpm", 0))
        ):
            tried.add(model_name)
            model_name = check_actual_model(
                conn,
                exclude_models=tried,
                input_tokens=input_tokens,
                target_name=target_name,
            )
            continue

        metrics = get_current_metrics(conn, model_name, reset_time)
        try:
            internal_quota_gate_keeping(conn, model_name, reset_time, metrics, input_tokens)
            metrics = external_quota_gate_keeping(conn, model_name, reset_time, metrics, input_tokens)
            break
        except QuotaExhaustedError as e:
            logging.warning(f"{e}. Переключаемся на следующую доступную модель...")
            tried.add(model_name)
            model_name = check_actual_model(
                conn,
                exclude_models=tried,
                input_tokens=input_tokens,
                target_name=target_name,
            )

    # 6. Расчёт Dynamic Pacing
    dynamic_delay = 0
    model_limits = config.MODEL_LIMITS.get(model_name, {})
    max_rpm = model_limits.get("max_rpm", 0)
    max_tpm = model_limits.get("max_tpm", 0)
    max_rpd = model_limits.get("max_rpd", 0)

    if max_rpm > 0:
        rpm_usage_percent = (metrics.get("local_rpm", 0) / max_rpm) * 100
        if rpm_usage_percent > 80:
            dynamic_delay = (config.PACING_DELAY or 1) * 1.5

    global_rpm_limit = config.GLOBAL_RPM_LIMIT or 0
    global_tpm_limit = config.GLOBAL_TPM_LIMIT or 0

    global_rpm_pct = round((metrics.get("rpm", 0) / global_rpm_limit) * 100, 1) if global_rpm_limit > 0 else 0
    global_tpm_pct = round((metrics.get("tpm", 0) / global_tpm_limit) * 100, 1) if global_tpm_limit > 0 else 0
    local_rpm_pct = round((metrics.get("local_rpm", 0) / max_rpm) * 100, 1) if max_rpm > 0 else 0
    local_tpm_pct = round((metrics.get("local_tpm", 0) / max_tpm) * 100, 1) if max_tpm > 0 else 0

    model_rpd_usage = metrics.get("local_rpd", 0)
    model_rpd_pct = round((model_rpd_usage / max_rpd) * 100, 1) if max_rpd > 0 else 0

    report = {
        "model_name": model_name,
        "local_sensor": "PASSED (Темп запросов в норме)",
        "circuit_breaker": "PASSED (Модель доступна)",
        "historical_health": "PASSED (Аномалий в логах не обнаружено)",
        "db_protection": "PASSED (Нагрузка на БД в норме)",
        "quota_gatekeeping": "PASSED (Внутренние и внешние лимиты в норме)",
        "global_rpm_usage": f"{metrics.get('rpm', 0)} / {global_rpm_limit} ({global_rpm_pct}%)",
        "global_tpm_usage": f"{metrics.get('tpm', 0)} / {global_tpm_limit} ({global_tpm_pct}%)",
        "model_rpm_usage": f"{metrics.get('local_rpm', 0)} / {max_rpm} ({local_rpm_pct}%)",
        "model_tpm_usage": f"{metrics.get('local_tpm', 0)} / {max_tpm} ({local_tpm_pct}%)",
        "model_rpd_usage": f"{model_rpd_usage} / {max_rpd} ({model_rpd_pct}%)",
        "dynamic_delay_sec": f"{dynamic_delay}",
    }

    return model_name, input_tokens, metrics, report, reset_time, contents, file_meta


def internal_quota_gate_keeping(conn, model_name, reset_time, metrics, input_tokens):
    global_tpm = config.GLOBAL_TPM_LIMIT
    global_rpm = config.GLOBAL_RPM_LIMIT

    if global_tpm and input_tokens >= global_tpm:
        raise RuntimeError(f"Размер промпта ({input_tokens} токенов) превышает GLOBAL_TPM_LIMIT ({global_tpm}).")
    while global_tpm and (metrics["tpm"] + input_tokens) >= global_tpm:
        logging.warning("[WAIT] Лимит глобального TPM. Сон 15 сек...")
        time.sleep(15)
        metrics = get_current_metrics(conn, model_name, reset_time)

    while global_rpm and metrics["rpm"] >= global_rpm:
        wait_sec = metrics.get("rpm_wait_sec", 0)
        sleep_duration = (wait_sec + 1) if wait_sec > 0 else (config.PACING_DELAY or 5)
        logging.warning(f"[WAIT] Лимит глобального RPM. Сон {int(sleep_duration)} сек (по часам БД)...")
        time.sleep(sleep_duration)
        metrics = get_current_metrics(conn, model_name, reset_time)

    return True


def external_quota_gate_keeping(conn, model_name, reset_time, metrics, input_tokens):
    """
    Контролирует лимиты конкретной выбранной модели API (согласно квотам Google).
    """
    limits = config.MODEL_LIMITS.get(model_name)
    if not limits:
        raise RuntimeError(f"Конфигурация лимитов для модели {model_name} не найдена!")

    if metrics.get("local_rpd", 0) >= limits.get("max_rpd", 0):
        raise QuotaExhaustedError(f"Локальный лимит RPD исчерпан для {model_name}")

    while (metrics.get("local_tpm", 0) + input_tokens) >= limits.get("max_tpm", 0):
        logging.warning(f"[ЗАЩИТА] Близко к лимиту TPM для {model_name}. Ожидание 15 сек...")
        time.sleep(15)
        metrics = get_current_metrics(conn, model_name, reset_time)

    while metrics.get("local_rpm", 0) >= limits.get("max_rpm", 0):
        logging.warning(f"[ЗАЩИТА] Лимит RPM для {model_name} достигнут. Пауза 10 сек...")
        time.sleep(10)
        metrics = get_current_metrics(conn, model_name, reset_time)

    return metrics
