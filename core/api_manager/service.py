import logging
import time
import traceback

try:
    import psycopg
except ImportError:
    psycopg = None

try:
    import psycopg2
except ImportError:
    psycopg2 = None

import api_manager.config as config
from api_manager.config import MODEL_LIMITS, reload_config
from api_manager.api_utils.api_defend import validate_system_state
from api_manager.api_utils.api_utils import (
    check_actual_model,
    countdown_timer,
    display_report,
    execute_with_retry,
    model_rotation,
)
from api_manager.db_utils.db_utils import (
    db_execute,
    log_request_blob,
    log_request_start,
)

# Собираем кортеж ошибок соединения для поддержки как нового psycopg (v3), так и legacy psycopg2
_DB_OPERATIONAL_ERRORS = tuple(
    err for err in (
        getattr(psycopg, "OperationalError", None),
        getattr(psycopg2, "OperationalError", None),
    )
    if err is not None
)

_cleanup_done = False


def _stage_execution(
    client,
    model_name,
    contents,
    conn,
    source_uuid,
    prompt_text,
    input_tokens,
    target_name,
    file_path,
    file_meta,
):
    request_id = log_request_start(
        conn,
        source_uuid,
        prompt_text,
        model_name,
        input_tokens,
        target_name,
        file_meta=file_meta,
    )

    if file_path:
        log_request_blob(conn, request_id, file_path)

    response_text = execute_with_retry(client, model_name, contents, conn, request_id)
    logging.info("Исполнение успешно завершено.")
    return response_text


def _stage_rotation(client, prompt_text, contents, conn, model_name, input_tokens):
    USE_STATIC_MODEL = True
    STATIC_MODEL_NAME = "gemini-3.1-flash-lite"

    if USE_STATIC_MODEL:
        return STATIC_MODEL_NAME, input_tokens

    return model_rotation(conn, model_name)


def _stage_validation(client, prompt_text, conn, model_name, file_path):
    _, input_tokens, _, report, _, contents, file_meta = validate_system_state(
        conn, client, model_name, prompt_text, file_path
    )

    if not model_name:
        raise ValueError("Не удалось определить активную модель из БД.")

    display_report(report)

    return model_name, contents, file_meta, input_tokens


def _ensure_cache_cleanup(conn):
    """Выполняет очистку кэша только один раз за сессию."""
    global _cleanup_done
    if not _cleanup_done:
        try:
            db_execute(conn, "CLEANUP_OLD_BLOBS", ())
            _cleanup_done = True
            logging.info("Очистка кэша BLOB-ов выполнена.")
        except Exception as e:
            logging.warning(f"Не удалось очистить кэш BLOB-ов: {e}")


def secure_api_call(
    client,
    prompt_text,
    conn,
    source_uuid,
    model_name="gemini-3.1-flash-lite",
    target_name="technical",
    file_path=None,
):
    if client is None:
        raise ValueError("Передан пустой client (ожидается инициализированный genai.Client).")
    if conn is None:
        raise ValueError("Передан пустой conn (ожидается активное соединение из db_connection.get_conn).")

    _ensure_cache_cleanup(conn)
    reload_config()

    try:
        # Этап 1: Валидация и подготовка
        model_name, contents, file_meta, input_tokens = _stage_validation(
            client, prompt_text, conn, model_name, file_path
        )

        # Этап 2: Ротация и выбор модели
        model_name, input_tokens = _stage_rotation(
            client, prompt_text, contents, conn, model_name, input_tokens
        )

        # Этап 3: Исполнение
        return _stage_execution(
            client,
            model_name,
            contents,
            conn,
            source_uuid,
            prompt_text,
            input_tokens,
            target_name,
            file_path,
            file_meta,
        )

    except _DB_OPERATIONAL_ERRORS as e:
        logging.critical(f"Критическая ошибка соединения с БД: {e}. Пауза 60 сек.")
        countdown_timer(60)
        return None

    except SystemExit:
        raise

    except Exception as e:
        logging.error(f"Ошибка в процессе исполнения: {e}")
        traceback.print_exc()
        return None


__all__ = ["secure_api_call", "config", "MODEL_LIMITS"]
