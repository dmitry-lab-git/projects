import builtins
import logging
import os
import sys
from pathlib import Path
from google import genai

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    force=True,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

try:
    from doc_ingress_hub import config as hub_config
    from doc_ingress_hub.classifier import run_ai_triage
    from doc_ingress_hub.ingestor import run_ingestion
    from doc_ingress_hub.janitor import run_buffer_cleanup
except ModuleNotFoundError:
    import config as hub_config
    from classifier import run_ai_triage
    from ingestor import run_ingestion
    from janitor import run_buffer_cleanup

try:
    from receipts_processor.pipeline import run_receipts_pipeline
    from receipts_processor.prompt_manager import PROMPT_CONTENT as RECEIPT_PROMPT
except Exception as e:
    run_receipts_pipeline = None
    RECEIPT_PROMPT = None
    logging.warning(f"[MasterPipeline] receipts_processor недоступен: {e}", exc_info=True)


def _install_pool_shutdown_hook():
    prev_hook = sys.unraisablehook
    finalization_err = getattr(builtins, "PythonFinalizationError", None)

    def _hook(unraisable):
        if (
            finalization_err is not None
            and unraisable.exc_type is finalization_err
            and getattr(unraisable.object, "__name__", "") == "ConnectionPool.__del__"
        ):
            return
        if prev_hook is not None:
            prev_hook(unraisable)

    sys.unraisablehook = _hook


def run_master_pipeline():
    _install_pool_shutdown_hook()
    api_key = (hub_config.GEMINI_API_KEY or os.getenv("GEMINI_API_KEY", "")).strip()
    if not api_key:
        raise ValueError("GEMINI_API_KEY не найден ни в Vault, ни в окружении")

    client = genai.Client(api_key=api_key)
    has_errors = False

    # ЭТАП 1: Захват файлов (управляет собственным подключением к БД)
    try:
        logging.info("=== ЭТАП 1: Захват файлов из Ingress ===")
        ingest_stats = run_ingestion()
        if ingest_stats.get("errors", 0) > 0:
            has_errors = True
    except Exception as e:
        has_errors = True
        logging.error(f"[MasterPipeline] Ошибка на этапе захвата (Ingestor): {e}", exc_info=True)

    # ЭТАП 2: AI-классификация и индексация
    try:
        with hub_config.get_household_conn() as conn, hub_config.get_ledger_conn() as ledger_conn:
            logging.info("=== ЭТАП 2: AI-классификация и индексация (Triage) ===")
            run_ai_triage(conn, client, ledger_conn=ledger_conn)

            # logging.info("=== ЭТАП 4: Очистка буфера старше 90 дней ===")
            # run_buffer_cleanup(conn)
    except Exception as e:
        has_errors = True
        logging.error(f"[MasterPipeline] Ошибка на этапе классификации (Triage): {e}", exc_info=True)

    # ЭТАП 3: Предметный обработчик чеков
    if run_receipts_pipeline is not None:
        logging.info("=== ЭТАП 3: Запуск предметного обработчика чеков (receipts_processor) ===")
        try:
            with hub_config.get_ledger_conn() as ledger_conn:
                run_receipts_pipeline(
                    client=client,
                    prompt_text=RECEIPT_PROMPT,
                    input_dir=str(hub_config.RECEIPTS_INPUT_DIR),
                    temp_dir=str(hub_config.RECEIPTS_TEMP_DIR),
                    output_dir=str(hub_config.RECEIPTS_OUTPUT_DIR),
                    conn=ledger_conn,
                )
        except Exception as e:
            has_errors = True
            logging.error(f"[MasterPipeline] Ошибка в receipts_processor: {e}", exc_info=True)

    if has_errors:
        logging.error("[MasterPipeline] Выполнение завершено с ошибками. Возвращаем код 1.")
        sys.exit(1)


if __name__ == "__main__":
    run_master_pipeline()
