import logging
import os
import sys
from pathlib import Path
from google import genai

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

    def _hook(unraisable):
        if (
            unraisable.exc_type is PythonFinalizationError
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

    try:
        with hub_config.get_household_conn() as conn, hub_config.get_ledger_conn() as ledger_conn:
            logging.info("=== ЭТАП 1: Захват файлов из Ingress ===")
            run_ingestion()

            logging.info("=== ЭТАП 2: AI-классификация и индексация (Triage) ===")
            run_ai_triage(conn, client, ledger_conn=ledger_conn)

            # logging.info("=== ЭТАП 4: Очистка буфера старше 90 дней ===")
            # run_buffer_cleanup(conn)
    except Exception as e:
        logging.error(f"[MasterPipeline] Ошибка на этапах doc_ingress_hub: {e}", exc_info=True)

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
            logging.error(f"[MasterPipeline] Ошибка в receipts_processor: {e}", exc_info=True)


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        force=True,
    )
    run_master_pipeline()