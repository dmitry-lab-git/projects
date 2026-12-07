import os

# Профили проектов в Vault (platform_meta.vault)
VAULT_PROJECT = os.getenv("RECEIPTS_DB_PROFILE", "doc_ingress_hub_ledger")
GEMINI_SECRET_PROJECT = os.getenv("GEMINI_SECRET_PROFILE", "doc_ingress_hub")


# Директории по умолчанию (могут переопределяться аргументами run_receipts_pipeline)
DEFAULT_INPUT_DIR = os.path.abspath(os.getenv("RECEIPTS_INPUT_DIR", "./data/input"))
DEFAULT_TEMP_DIR = os.path.abspath(os.getenv("RECEIPTS_TEMP_DIR", "./data/temp"))
DEFAULT_OUTPUT_DIR = os.path.abspath(os.getenv("RECEIPTS_OUTPUT_DIR", "./data/output"))

# Константы
VALID_EXTENSIONS = ('.jpg', '.jpeg', '.png', '.pdf', '.webp')
SCHEMA_NAME = "processing"

# Базовые локальные статусы
STATUS_READY = 'READY_TO_SEND'
STATUS_UNREADABLE = 'UNREADABLE'
STATUS_REJECTED = 'REJECTED'

# Системные статусы маршрутизации
STATUS_PROCESSING = 'PROCESSING'

# Терминальные и статусы исключений
STATUS_FINISHED = 'FINISHED'
STATUS_API_ERROR = 'API_ERROR'
STATUS_NEEDS_REVIEW = 'NEEDS_REVIEW'
