# Receipts Processor (`receipts_processor`)

A modular document ingestion and extraction pipeline for processing receipt images and PDFs. It validates incoming files, indexes metadata and compressed binary blobs into PostgreSQL, extracts structured transaction and legal entity data via `api_manager` (Gemini API), and manages atomic file lifecycle transitions across staging and archive directories.

---

## Architecture & File Lifecycle

The pipeline operates as a stateful, loop-protected queue processor backed by `db_connection` (`psycopg` v3 connection pools) and `platform_meta.vault`:

1. **Ingestion, Deduplication & Validation (`input_dir` -> `temp_dir`)**
   * Scans `input_dir` and its `Important/` subdirectory for supported formats (`.jpg`, `.jpeg`, `.png`, `.pdf`, `.webp`).
   * Computes SHA-256 hashes (`GET_FILE_AND_BLOB_STATUS_BY_HASH`) to skip full duplicates or backfill missing binary blobs into `processing.source_file_blobs`.
   * Validates MIME signatures (`python-magic`), minimum image dimensions (`>= 400x400`), and PDF encryption status (`pypdf`).
   * Registers metadata in `processing.source_files` and compressed payload in `processing.source_file_blobs` within a single transaction, renames the working copy to `<UUID><ext>`, and transfers it to `temp_dir` (moving regular files, copying `Important/` files to preserve originals).

2. **AI Extraction & Persistence (`temp_dir`)**
   * Preloads workflow statuses via `StatusRegistry` and pulls `READY_TO_SEND` records from `processing.source_files` (up to `MAX_ITERATIONS = 200` per run).
   * Calls `api_manager.service.secure_api_call` using an externally managed `genai.Client` and pooled database connection.
   * Parses the JSON payload, resolves or creates legal entities in `dicts.legal_entities`, maps currency codes, and inserts all extracted receipts from the image/PDF into `processing.receipts` within a single atomic transaction (rolling back to `NEEDS_REVIEW` if any receipt in a multi-receipt file fails).

3. **Archival (`temp_dir` -> `output_dir`)**
   * After database commit succeeds, moves `<UUID><ext>` from `temp_dir` to `output_dir` and records the final `file_path` with status `FINISHED`.

---

## Prerequisites & Configuration

All database credentials and API keys are resolved via **`db_connection`** and **Vault** (`platform_meta.vault`)—no local `.env` files are required.

### Environment Variables (Optional Overrides)

| Variable | Default | Description |
| :--- | :--- | :--- |
| `RECEIPTS_DB_PROFILE` | `receipts_processor` | Vault project profile for PostgreSQL connection pool (e.g., `doc_ingress_hub_ledger`) |
| `GEMINI_SECRET_PROFILE` | `RECEIPTS_DB_PROFILE` | Vault project profile containing `GEMINI_API_KEY` (e.g., `doc_ingress_hub`) |
| `RECEIPTS_INPUT_DIR` | `./data/input` | Default directory for incoming raw files (supports `Important/` subfolder) |
| `RECEIPTS_TEMP_DIR` | `./data/temp` | Default staging directory during API processing |
| `RECEIPTS_OUTPUT_DIR` | `./data/output` | Default archive directory for completed files |

### Required System Libraries
* `libmagic` (required by `python-magic` for MIME type detection)
* Python packages: `psycopg[binary,pool]`, `google-genai`, `python-magic`, `Pillow`, `pypdf`

---

## Usage

### 1. Programmatic Invocation (Orchestrator Integration)

Import `run_receipts_pipeline` and pass an initialized `genai.Client`, directory paths, and either a Vault `db_profile` or an active `psycopg` connection (`conn`):

```python
import os
from datetime import datetime
from google import genai
from db_connection.vault_loader import get_secrets_for_project
from receipts_processor.pipeline import run_receipts_pipeline
from receipts_processor.prompt_manager import PROMPT_CONTENT

DB_PROFILE = os.getenv("RECEIPTS_DB_PROFILE", "doc_ingress_hub_ledger")
SECRET_PROFILE = os.getenv("GEMINI_SECRET_PROFILE", "doc_ingress_hub")

api_key = (
    get_secrets_for_project(DB_PROFILE).get("GEMINI_API_KEY")
    or get_secrets_for_project(SECRET_PROFILE).get("GEMINI_API_KEY")
    or os.getenv("GEMINI_API_KEY", "")
)
client = genai.Client(api_key=api_key)

today_str = datetime.now().strftime("%Y-%m-%d")

# Option A: Let run_receipts_pipeline manage the pooled connection via db_profile
run_receipts_pipeline(
    client=client,
    prompt_text=PROMPT_CONTENT,
    input_dir="/mnt/c/Personal/Projects/Ingress/receipts_income",
    temp_dir=f"/mnt/c/Personal/Projects/Archive_Buffer/{today_str}",
    output_dir="/mnt/c/Personal/Projects/ingress_storage/finance",
    db_profile=DB_PROFILE,
)

# Option B: Reuse an existing connection from db_connection.get_conn(...)
# with get_conn(DB_PROFILE) as conn:
#     run_receipts_pipeline(
#         client=client,
#         prompt_text=PROMPT_CONTENT,
#         input_dir="/path/to/inbox",
#         temp_dir="/path/to/staging",
#         output_dir="/path/to/archive",
#         conn=conn,
#     )
```

### 2. CLI Execution

```bash
cd ~/Projects/core
source venv/bin/activate

# Run indexing only (input_dir -> temp_dir)
RECEIPTS_DB_PROFILE=doc_ingress_hub_ledger python -m receipts_processor.indexer

# Run full pipeline (index + API extraction + move to output_dir)
RECEIPTS_DB_PROFILE=doc_ingress_hub_ledger GEMINI_SECRET_PROFILE=doc_ingress_hub python -m receipts_processor.pipeline
```

---

## Module Structure

```text
receipts_processor/
├── __init__.py              # Registers SQL queries into QueryRegistry
├── config.py                # Vault profile names, default paths, and status constants
├── indexer.py               # File validation, SHA-256 deduplication, BLOB compression, and input -> temp transfer
├── pipeline.py              # Main queue loop, API orchestration, and atomic temp -> output move
├── document_processor.py    # JSON validation, legal entity lookup/creation, and receipt inserts
├── prompt_manager.py        # System prompt definitions and JSON schema contract for receipt extraction
├── status_manager.py        # Preloaded StatusRegistry cache for database status IDs
└── db_utils/
    └── db_queries.py        # Parameterized SQL queries for processing and dicts schemas
```

---

## Database Tables

* **`processing.source_files`** — Tracks file metadata, hashes, current physical `file_path`, and lifecycle statuses (`READY_TO_SEND`, `PROCESSING`, `FINISHED`, `API_ERROR`, `NEEDS_REVIEW`, `REJECTED`, `UNREADABLE`, `DELETED`).
* **`processing.source_file_blobs`** — Stores compressed image/PDF payloads, MIME types, and compression ratios linked to `source_files`.
* **`processing.receipts`** — Stores parsed receipt line items, amounts, timestamps, and raw JSON payloads linked to `source_files`.
* **`dicts.legal_entities`** — Reference table for merchants/issuers deduplicated by tax ID (`tax_number`).
* **`dicts.dict_statuses` & `dicts.dicts_currencies`** — Lookup dictionaries for workflow statuses and currency UUIDs.
