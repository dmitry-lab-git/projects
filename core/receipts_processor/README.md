# Receipts Processor (`receipts_processor`)

A modular document ingestion and extraction pipeline for processing receipt images and PDFs. It validates incoming files, indexes metadata into PostgreSQL, extracts structured transaction and legal entity data via `api_manager` (Gemini API), and manages file lifecycle transitions across staging and archive directories.

---

## Architecture & File Lifecycle

The pipeline operates as a stateful, loop-protected queue processor backed by `db_connection` (`psycopg` v3 connection pools) and `platform_meta.vault`:

1. **Ingestion & Validation (`input_dir` -> `temp_dir`)**
   * Scans `input_dir` for supported formats (`.jpg`, `.jpeg`, `.png`, `.pdf`, `.webp`).
   * Computes SHA-256 hashes to prevent global duplicates (`CHECK_FINISHED_BY_HASH`).
   * Validates MIME signatures (`python-magic`), minimum image dimensions (`>= 400x400`), and PDF encryption status (`pypdf`).
   * Registers the record in `processing.source_files` and atomically moves the file into `temp_dir`.

2. **AI Extraction & Persistence (`temp_dir`)**
   * Pulls `READY_TO_SEND` records from `processing.source_files` (up to `MAX_ITERATIONS = 200` per run).
   * Calls `api_manager.service.secure_api_call` using an externally managed `genai.Client` and pooled database connection.
   * Parses the JSON payload, resolves or creates legal entities in `dicts.legal_entities`, maps currency codes, and inserts extracted receipts into `processing.receipts`.

3. **Archival (`temp_dir` -> `output_dir`)**
   * Once all receipts from a file are committed to the database, moves the source file from `temp_dir` to `output_dir` and updates both `status_id` (`FINISHED`) and `file_path` in `processing.source_files`.

---

## Prerequisites & Configuration

All database credentials and API keys are resolved via **`db_connection`** and **Vault** (`platform_meta.vault`)—no local `.env` files are required.

### Environment Variables (Optional Overrides)

| Variable | Default | Description |
| :--- | :--- | :--- |
| `RECEIPTS_DB_PROFILE` | `receipts_processor` | Vault project profile for PostgreSQL connection pool |
| `GEMINI_SECRET_PROFILE` | `RECEIPTS_DB_PROFILE` | Vault project profile containing `GEMINI_API_KEY` |
| `RECEIPTS_INPUT_DIR` | `./data/input` | Default directory for incoming raw files |
| `RECEIPTS_TEMP_DIR` | `./data/temp` | Default staging directory during API processing |
| `RECEIPTS_OUTPUT_DIR` | `./data/output` | Default archive directory for completed files |

### Required System Libraries
* `libmagic` (required by `python-magic` for MIME type detection)
* Python packages: `psycopg[binary,pool]`, `google-genai`, `python-magic`, `Pillow`, `pypdf`

---

## Usage

### 1. Programmatic Invocation (Recommended)

Import `run_receipts_pipeline` from an orchestrator service and pass explicit directory paths along with an initialized `genai.Client`:

```python
import os
from google import genai
from db_connection import close_all_pools
from db_connection.vault_loader import get_secrets_for_project
from receipts_processor.pipeline import run_receipts_pipeline
from receipts_processor.prompt_manager import PROMPT_CONTENT

SECRET_PROFILE = os.getenv("GEMINI_SECRET_PROFILE", "receipts_processor")
api_key = get_secrets_for_project(SECRET_PROFILE).get("GEMINI_API_KEY") or os.getenv("GEMINI_API_KEY")

client = genai.Client(api_key=api_key)

try:
    run_receipts_pipeline(
        client=client,
        prompt_text=PROMPT_CONTENT,
        input_dir="/path/to/inbox",
        temp_dir="/path/to/staging",
        output_dir="/path/to/archive",
    )
finally:
    close_all_pools()
```

### 2. CLI Execution

Activate the virtual environment and run either the standalone indexer or the full pipeline:

```bash
cd ~/Projects/core
source venv/bin/activate

# Run indexing only (input_dir -> temp_dir)
python -m receipts_processor.indexer

# Run full pipeline (index + API extraction + move to output_dir)
python -m receipts_processor.pipeline
```

---

## Module Structure

```text
receipts_processor/
├── __init__.py              # Registers SQL queries into QueryRegistry
├── config.py                # Vault profile names, default paths, and status constants
├── indexer.py               # File validation, SHA-256 deduplication, and input -> temp move
├── pipeline.py              # Main queue loop, API orchestration, and temp -> output move
├── document_processor.py    # JSON validation, legal entity lookup/creation, and receipt inserts
├── prompt_manager.py        # System prompt definitions for receipt extraction
├── status_manager.py        # Status registry helpers
└── db_utils/
    └── db_queries.py        # Parameterized SQL queries for processing and dicts schemas
```

---

## Database Tables

* **`processing.source_files`** — Tracks file metadata, hashes, current physical `file_path`, and lifecycle statuses (`READY_TO_SEND`, `PROCESSING`, `FINISHED`, `API_ERROR`, `NEEDS_REVIEW`, `REJECTED`, `UNREADABLE`, `DELETED`).
* **`processing.receipts`** — Stores parsed receipt line items, amounts, timestamps, and raw JSON payloads linked to `source_files`.
* **`dicts.legal_entities`** — Reference table for merchants/issuers deduplicated by tax ID (`tax_number`).
* **`dicts.dict_statuses` & `dicts.dicts_currencies`** — Lookup dictionaries for workflow statuses and currency UUIDs.
