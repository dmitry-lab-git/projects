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


def _get_candidate_models(
    target_name="technical",
    preferred_model=None,
    exclude_models=None,
    strict_profile=True,
):
    """Формирует упорядоченный список моделей под конкретный target_name."""
    exclude = set(exclude_models or [])
    profile_list = config.TARGET_PROFILES.get(target_name) or config.ALLOWED_MODELS
    pool = profile_list if strict_profile else config.ALLOWED_MODELS

    ordered = []
    if preferred_model and preferred_model in pool and preferred_model not in exclude:
        ordered.append(preferred_model)

    for m in profile_list:
        if m in config.ALLOWED_MODELS and m not in ordered and m not in exclude:
            ordered.append(m)

    if not strict_profile:
        for m in config.ALLOWED_MODELS:
            if m not in ordered and m not in exclude:
                ordered.append(m)

    return ordered


def check_actual_model(conn, exclude_models=None, input_tokens=0, target_name="technical", preferred_model=None, fail_fast=False):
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

        if fail_fast:
            return None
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
    deadline_sec=30.0,
):
    if getattr(config, "PACING_DELAY", 0) > 0:
        countdown_timer(config.PACING_DELAY)

    active_model = model_name
    tried_models = set()
    same_model_retries = 0
    max_same_model_retries = max(1, config.DEFAULT_MAX_RETRIES or 3)
    deadline = time.monotonic() + deadline_sec

    while True:
        try:
            response = client.models.generate_content(model=active_model, contents=contents)
            logging.info(f"Получен ответ от {active_model}")

            current_res_text = response.text if getattr(response, "text", None) else "[]"
            out_t = response.usage_metadata.candidates_token_count if hasattr(response, "usage_metadata") else 0

            if not current_res_text or current_res_text == "[]":
                raise ValueError("Критическая ошибка: Модель вернула пустой ответ.")

            try:
                log_request_finish(conn, request_id, current_res_text, "FINISHED", out_t, actual_model=active_model)
                logging.info(f"✅ [БД] Ответ сохранен для ID: {request_id} (модель: {active_model})")
            except Exception as db_err:
                logging.critical(f"❌ Сбой записи финального статуса для ID: {request_id}: {db_err}")
                raise SystemExit("Остановка системы из-за сбоя записи финального статуса в БД.") from db_err

            return current_res_text

        except SystemExit:
            raise
        except Exception as e:
            logging.error(f"Ошибка ({active_model}): {e}")
            should_rotate, ban_sec = _is_model_overloaded_or_exhausted(e)

            if should_rotate:
                tried_models.add(active_model)
                try:
                    db_execute(conn, "BLOCK_MODEL_QUERY", (active_model, ban_sec))
                    logging.warning(f"Модель {active_model} отправлена в Circuit Breaker на {ban_sec} сек.")
                except Exception as block_err:
                    logging.warning(f"Не удалось записать блокировку модели {active_model}: {block_err}")

                if time.monotonic() < deadline:
                    next_model = check_actual_model(
                        conn,
                        exclude_models=tried_models,
                        input_tokens=input_tokens,
                        target_name=target_name,
                        fail_fast=True,
                    )
                    if next_model:
                        log_request_retry(conn, request_id, "ERROR_RETRY")
                        logging.info(f"🔄 Переключение модели: {active_model} -> {next_model}")
                        active_model = next_model
                        same_model_retries = 0
                        time.sleep(0.5)
                        continue

            decision = ExceptionHandler.handle(e, same_model_retries + 1, model_name=active_model)
            if (
                not should_rotate
                and decision["action"] == "RETRY"
                and same_model_retries < max_same_model_retries
                and time.monotonic() < deadline
            ):
                same_model_retries += 1
                log_request_retry(conn, request_id, decision["status_key"])
                wait_time = decision["delay"] or ((2 ** same_model_retries) + random.uniform(1, 3))
                countdown_timer(wait_time)
                continue

            log_request_finish(
                conn,
                request_id,
                None,
                decision["status_key"],
                0,
                error_msg=decision["error_msg"],
                actual_model=active_model,
            )
            raise

def json_serial(obj):
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    raise TypeError(f"Type {type(obj)} not serializable")
