import os
from datetime import datetime
from pathlib import Path
from db_connection import get_conn, get_cursor
from db_connection.vault_loader import get_secrets_for_project

# Профили подключений в core.db_connection
LEDGER_DB_PROFILE = os.getenv("LEDGER_DB_PROFILE", "doc_ingress_hub_ledger")
HOUSEHOLD_DB_PROFILE = os.getenv("HOUSEHOLD_DB_PROFILE", "doc_ingress_hub")
VAULT_PROJECT = os.getenv("DOC_INGRESS_VAULT_PROJECT", "doc_ingress_hub")

# Базовые пути (Windows-контур через /mnt/c)
INGRESS_ROOT = Path("/mnt/c/Personal/Projects/Ingress")
RECEIPTS_INGRESS_DIR = INGRESS_ROOT / "receipts_income"
RECEIPTS_IMPORTANT_DIR = RECEIPTS_INGRESS_DIR / "Important"
ARCHIVE_STORAGE = Path("/mnt/c/Personal/Projects/Archive_Buffer")
INGRESS_STORAGE = Path("/mnt/c/Personal/Projects/ingress_storage")
UNSORTED_DIR_NAME = "unsorted"

# Домены классификации и целевые схемы
ALLOWED_DOMAINS: tuple[str, ...] = (
    "culina",
    "gardening",
    "infrastructure",
    "medicine",
    "repair",
    "texere",
)

# Политика хранения (Retention Policy)
RETENTION_DAYS = 90  # Срок хранения обычных файлов в локальном буфере (в днях)

# Параметры изображений и поддерживаемых форматов
MAX_IMAGE_WIDTH = 1400
JPEG_QUALITY = 78
SUPPORTED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}

# Параметры AI-классификации и обогащения
TRIAGE_MODEL = "gemini-3.1-flash-lite"
PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "triage.txt"

# Секреты внешних сервисов из Vault (с fallback на окружение)
_VAULT_SECRETS = get_secrets_for_project(VAULT_PROJECT)
GEMINI_API_KEY = (
    (_VAULT_SECRETS.get("GEMINI_API_KEY") or os.getenv("GEMINI_API_KEY", "")).strip()
)
if GEMINI_API_KEY:
    os.environ.setdefault("GEMINI_API_KEY", GEMINI_API_KEY)


def get_db_conn(profile: str):
    """Возвращает контекстный менеджер соединения из пула core.db_connection."""
    return get_conn(profile)


def get_db_cursor(profile: str):
    """Возвращает контекстный менеджер курсора из пула core.db_connection."""
    return get_cursor(profile)


def get_ledger_conn():
    """Соединение с БД чеков (ledger)."""
    return get_conn(LEDGER_DB_PROFILE)


def get_household_conn():
    """Соединение с БД household (file_storage, dicts и доменные схемы)."""
    return get_conn(HOUSEHOLD_DB_PROFILE)


def get_ingress_db_connection():
    """Совместимость со старыми вызовами: возвращает соединение к БД чеков (ledger)."""
    return get_conn(LEDGER_DB_PROFILE)


# Пути для контура обработки чеков (receipts_processor)
RECEIPTS_INPUT_DIR = Path(
    os.getenv("RECEIPTS_INPUT_DIR", str(RECEIPTS_INGRESS_DIR))
)
RECEIPTS_TEMP_DIR = Path(
    os.getenv("RECEIPTS_TEMP_DIR", str(ARCHIVE_STORAGE / datetime.now().strftime("%Y-%m-%d")))
)
RECEIPTS_OUTPUT_DIR = Path(
    os.getenv("RECEIPTS_OUTPUT_DIR", str(INGRESS_STORAGE / "finance"))
)
