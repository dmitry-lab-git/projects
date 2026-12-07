import logging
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
from api_manager.api_utils.api_defend import validate_system_state
from api_manager.api_utils.api_utils import (
    countdown_timer,
    display_report,
    execute_with_retry,
    model_rotation,
)
from api_manager.config import MODEL_LIMITS, reload_config
from api_manager.db_utils.db_utils import (
    db_execute,
    log_request_blob,
    log_request_start,
)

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

    response_text = execute_with_retry(
        client,
        model_name,
        contents,
        conn,
        request_id,
        input_tokens=input_tokens,
        target_name=target_name,
    )
    logging.info("Исполнение успешно завершено.")
    return response_text


def _stage_rotation(conn, model_name, input_tokens, target_name, report):
    return model_rotation(
        conn,
        current_model=model_name,
        input_tokens=input_tokens,
        target_name=target_name,
        report=report,
    )


def _stage_validation(client, prompt_text, conn, model_name, file_path, target_name):
    model_name, input_tokens, _, report, _, contents, file_meta = validate_system_state(
        conn, client, model_name, prompt_text, file_path, target_name=target_name
    )

    if not model_name:
        raise ValueError("Не удалось определить активную модель из БД.")

    display_report(report)
    return model_name, contents, file_meta, input_tokens, report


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
    model_name="gemini-3.5-flash-lite",
    target_name="technical",
    file_path=None,
):
    if client is None:
        raise ValueError("Передан пустой client (ожидается инициализированный genai.Client).")
    if conn is None:
        raise ValueError("Передан пустой conn (ожидается активное соединение из db_connection.get_conn).")

    _ensure_cache_cleanup(conn)
    reload_config()
    config.reload_models_config()

    try:
        # Этап 1: Валидация, автовыбор доступной модели и подготовка
        model_name, contents, file_meta, input_tokens, report = _stage_validation(
            client, prompt_text, conn, model_name, file_path, target_name
        )

        # Этап 2: Ротация при перегрузке RPM
        model_name = _stage_rotation(
            conn, model_name, input_tokens, target_name, report
        )

        # Этап 3: Исполнение с автоматическим fallback при 503 / 429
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
