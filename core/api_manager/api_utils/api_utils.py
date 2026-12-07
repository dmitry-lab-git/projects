import logging
import random
import time
from datetime import date, datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from rich.console import Console
from rich.panel import Panel
from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn
from rich.table import Table

from api_manager import config
from api_manager.db_utils.db_utils import (
    check_system_overload,
    db_execute,
    get_current_metrics,
    is_model_blocked,
    log_request_finish,
    log_request_retry,
)
from api_manager.exceptions import (
    ContentPolicyViolationError,
    ExceptionHandler,
    QuotaExhaustedError,
    SecureAPIError,
)


def display_report(report):
    console = Console()
    table = Table(show_header=True, header_style="bold magenta")
    table.add_column("Параметр", style="dim")
    table.add_column("Статус / Значение")

    for key, value in report.items():
        display_key = key.replace("_", " ").capitalize()
        display_val = f"[green]{value}[/green]" if "PASSED" in str(value) else f"[red]{value}[/red]"
        table.add_row(display_key, display_val)

    console.print(Panel(table, title="[bold blue]Отчет валидации системы[/bold blue]", expand=False))


def get_google_quota_reset_timestamp():
    tz_california = ZoneInfo("America/Los_Angeles")
    now_california = datetime.now(tz_california)
    midnight_california = now_california.replace(hour=0, minute=0, second=0, microsecond=0)
    midnight_utc = midnight_california.astimezone(timezone.utc)
    return midnight_utc.strftime("%Y-%m-%d %H:%M:%S%z")


def countdown_timer(seconds):
    int_seconds = max(1, int(seconds))
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        transient=True,
    ) as progress:
        task = progress.add_task(f"Ожидание {int_seconds}с...", total=int_seconds)
        for _ in range(int_seconds):
            time.sleep(1)
            progress.update(task, advance=1)


def _get_candidate_models(target_name="technical", preferred_model=None, exclude_models=None):
    """Формирует упорядоченный список моделей под конкретный target_name."""
    exclude = set(exclude_models or [])
    profile_list = config.TARGET_PROFILES.get(target_name) or config.ALLOWED_MODELS

    ordered = []
    if preferred_model and preferred_model in config.ALLOWED_MODELS and preferred_model not in exclude:
        ordered.append(preferred_model)

    for m in profile_list:
        if m in config.ALLOWED_MODELS and m not in ordered and m not in exclude:
            ordered.append(m)

    for m in config.ALLOWED_MODELS:
        if m not in ordered and m not in exclude:
            ordered.append(m)

    return ordered


def check_actual_model(conn, exclude_models=None, input_tokens=0, target_name="technical", preferred_model=None):
    """
    Выбирает лучшую доступную модель с учётом:
    - профиля задачи (target_name),
    - блокировок Circuit Breaker,
    - размера входного промпта (max_tpm, чтобы не отдавать тяжёлые PDF в Gemma 15K TPM),
    - дневного расхода RPD и минутного RPM.
    """
    if check_system_overload(conn):
        logging.warning("Система перегружена (шторм запросов). Ожидание 30 сек.")
        countdown_timer(30)
        if check_system_overload(conn):
            raise RuntimeError("Критическая перегрузка БД: Шторм запросов продолжается")

    while True:
        reset_timestamp = get_google_quota_reset_timestamp()
        candidates = _get_candidate_models(
            target_name=target_name,
            preferred_model=preferred_model,
            exclude_models=exclude_models,
        )

        for model in candidates:
            limits = config.MODEL_LIMITS.get(model, {})
            max_tpm = limits.get("max_tpm", 0)
            max_rpd = limits.get("max_rpd", 0)
            max_rpm = limits.get("max_rpm", 0)

            # 1. Отсекаем модели, в которые промпт физически не влезает по TPM (например, Gemma 15K)
            if input_tokens > 0 and max_tpm > 0 and input_tokens >= max_tpm:
                continue

            # 2. Пропускаем модели в Circuit Breaker
            if is_model_blocked(conn, model):
                continue

            try:
                metrics = get_current_metrics(conn, model, reset_timestamp)
            except RuntimeError as e:
                logging.critical(f"Сбой БД при выборе модели: {e}. Пауза 30 сек.")
                countdown_timer(30)
                break

            used_rpd = metrics.get("local_rpd", 0)
            used_rpm = metrics.get("local_rpm", 0)
            used_tpm = metrics.get("local_tpm", 0)

            if used_rpd < max_rpd and used_rpm < max_rpm and (used_tpm + input_tokens) < max_tpm:
                return model

        logging.critical("[СТОП-КРАН] Нет доступных моделей (лимиты исчерпаны или в бане). Пауза 60 сек.")
        countdown_timer(60)


def model_rotation(conn, current_model, input_tokens=0, target_name="technical", report=None):
    """Проверяет необходимость ротации при высокой нагрузке RPM или переходе на альтернативу."""
    dynamic_delay = float((report or {}).get("dynamic_delay_sec", 0))
    if dynamic_delay <= 0:
        return current_model

    logging.info(f"[{current_model}] Высокая загрузка RPM ({dynamic_delay}с), ищем альтернативу...")
    alt_model = check_actual_model(
        conn,
        exclude_models={current_model},
        input_tokens=input_tokens,
        target_name=target_name,
    )
    if alt_model and alt_model != current_model:
        logging.info(f"-> Ротация: {current_model} => {alt_model}")
        return alt_model

    return current_model


def _is_model_overloaded_or_exhausted(err: Exception) -> tuple[bool, int]:
    """
    Определяет, нужно ли переключить модель и на сколько секунд поставить её в Circuit Breaker.
    Возвращает (should_rotate, ban_seconds).
    """
    msg = str(err).upper()
    if "503" in msg or "UNAVAILABLE" in msg or "HIGH DEMAND" in msg:
        return True, 300
    if "429" in msg or "RESOURCE_EXHAUSTED" in msg or "QUOTA" in msg:
        return True, 900
    if "404" in msg or "NOT_FOUND" in msg:
        return True, 86400
    return False, 0


def execute_with_retry(
    client,
    model_name,
    contents,
    conn,
    request_id,
    input_tokens=0,
    target_name="technical",
):
    """
    Выполняет запрос к Gemini API с автоматическим переключением модели (fallback)
    при ошибках 503 UNAVAILABLE / 429 RESOURCE_EXHAUSTED и повтором при сетевых сбоях.
    """
    if hasattr(config, "PACING_DELAY") and config.PACING_DELAY and config.PACING_DELAY > 0:
        countdown_timer(config.PACING_DELAY)

    active_model = model_name
    tried_models = set()
    max_attempts = max(3, config.DEFAULT_MAX_RETRIES or 3)

    for attempt in range(1, max_attempts + 1):
        try:
            response = client.models.generate_content(model=active_model, contents=contents)
            logging.info(f"Получен ответ от {active_model} (Попытка {attempt})")

            current_res_text = response.text if hasattr(response, "text") and response.text else "[]"
            out_t = response.usage_metadata.candidates_token_count if hasattr(response, "usage_metadata") else 0

            if not current_res_text or current_res_text == "[]":
                raise ValueError("Критическая ошибка: Модель вернула пустой ответ.")

            try:
                log_request_finish(conn, request_id, current_res_text, "FINISHED", out_t)
                logging.info(f"✅ [БД] Ответ успешно сохранен для ID: {request_id} (модель: {active_model})")
            except Exception as db_err:
                logging.critical(
                    f"❌ [КРИТИЧЕСКАЯ ОШИБКА] Ответ получен, но запись в БД не удалась! "
                    f"ID: {request_id}. Ошибка: {db_err}"
                )
                raise SystemExit("Остановка системы из-за сбоя записи финального статуса в БД.") from db_err

            return current_res_text

        except Exception as e:
            if isinstance(e, SystemExit):
                raise e

            logging.error(f"Ошибка на попытке {attempt} ({active_model}): {e}")
            should_rotate, ban_sec = _is_model_overloaded_or_exhausted(e)

            if should_rotate and attempt < max_attempts:
                tried_models.add(active_model)
                try:
                    db_execute(conn, "BLOCK_MODEL_QUERY", (active_model, ban_sec))
                    logging.warning(f"Модель {active_model} отправлена в Circuit Breaker на {ban_sec} сек.")
                except Exception as block_err:
                    logging.warning(f"Не удалось записать блокировку модели {active_model}: {block_err}")

                log_request_retry(conn, request_id, "ERROR_RETRY")
                next_model = check_actual_model(
                    conn,
                    exclude_models=tried_models,
                    input_tokens=input_tokens,
                    target_name=target_name,
                )
                logging.info(f"🔄 Переключение модели при сбое: {active_model} -> {next_model}")
                active_model = next_model
                time.sleep(1)
                continue

            decision = ExceptionHandler.handle(e, attempt, model_name=active_model)

            if decision["action"] == "RETRY" and attempt < max_attempts:
                log_request_retry(conn, request_id, decision["status_key"])
                wait_time = decision["delay"] or ((2 ** attempt) + random.uniform(1, 3))
                logging.info(f"Ожидание {wait_time:.2f} сек перед следующей попыткой...")
                countdown_timer(wait_time)
                continue

            log_request_finish(
                conn,
                request_id,
                None,
                decision["status_key"],
                0,
                error_msg=decision["error_msg"],
            )
            raise e

    log_request_finish(conn, request_id, None, "ERROR_RETRY", 0, error_msg="MAX_RETRIES_EXCEEDED")
    raise RuntimeError(f"Исчерпаны все {max_attempts} попытки для запроса {request_id}")


def json_serial(obj):
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    raise TypeError(f"Type {type(obj)} not serializable")
