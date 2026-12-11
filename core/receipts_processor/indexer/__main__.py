import logging

from db_connection import get_conn
from receipts_processor.config import DEFAULT_INPUT_DIR, DEFAULT_TEMP_DIR, VAULT_PROJECT
from receipts_processor.indexer.runner import index_files

logging.basicConfig(level=logging.INFO, force=True)
with get_conn(VAULT_PROJECT) as conn:
    index_files(conn, DEFAULT_INPUT_DIR, DEFAULT_TEMP_DIR)
logging.info("Индексация завершена успешно.")
