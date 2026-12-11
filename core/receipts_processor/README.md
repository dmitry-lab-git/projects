# Receipts Processor (`receipts_processor`)

A modular document ingestion, extraction, archival, and transaction-enrichment pipeline for receipt images and PDFs. It validates incoming files, indexes metadata and compressed binary blobs into PostgreSQL, extracts structured receipt and legal entity data via `api_manager` (Gemini API), archives processed files, and enriches `IMPORTED` records in `processing.pre_staging_transactions` before promoting them to `audit.staging_transactions`.

---

## Architecture & File Lifecycle

The pipeline operates as a loop-protected queue processor backed by `db_connection` (`psycopg` v3 connection pools) and `platform_meta.vault`:

1. **Ingestion, Deduplication & Validation (`input_dir` -> `temp_dir`)**
   * Scans `input_dir` and its `Important/` subdirectory for supported formats (`.jpg`, `.jpeg`, `.png`, `.pdf`, `.webp`).
   * Computes SHA-256 hashes to skip full duplicates or backfill missing binary blobs into `processing.source_file_blobs`.
   * Validates MIME signatures (`python-magic`: `image/jpeg`, `image/png`, `image/webp`, `application/pdf`), minimum image dimensions (`>= 400x400`), and PDF encryption status (`pypdf`).
   * Registers metadata in `processing.source_files` and compressed payload in `processing.source_file_blobs`, renames the working copy to `<UUID><ext>`, and moves regular files (or copies `Important/` files to preserve originals) into `temp_dir`.

2. **AI Extraction & Persistence (`temp_dir`)**
   * Builds the extraction prompt dynamically in `prompt_manager.py` by joining `promts/extraction/base.txt` with non-`_` `.txt` files in `promts/extraction/` (currently `activity_history.txt`).
   * Preloads workflow statuses via `StatusRegistry` and pulls `READY_TO_SEND` records from `processing.source_files` (up to `MAX_ITERATIONS = 200` per run).
   * Calls `api_manager.service.secure_api_call`, parses JSON and normalizes `document_kind` (`fiscal_receipt`, `payment_confirmation`, `activity_history`, `other`) via `pipeline.parsing`, resolves or creates legal entities in `dicts.legal_entities`, maps currency codes, and inserts extracted receipts into `processing.receipts` (rolling back to `NEEDS_REVIEW` on failure).

3. **Archival (`temp_dir` -> `output_dir`)**
   * After database commit succeeds, moves `<UUID><ext>` from `temp_dir` to `output_dir` and records the final `file_path` with status `FINISHED`.

4. **Transaction Enrichment & Staging Promotion (`transaction_enricher`)**
   * Invoked at the end of `run_receipts_pipeline` via `run_enrichment_pipeline(client=client, conn=conn)`.
   * Loads `promts/enrichment/base.txt` and active records from `dicts.*` plus `processing.transaction_templates` (`match_rule IS NOT NULL`).
   * Pulls `IMPORTED` rows from `processing.pre_staging_transactions` (`GET_NEXT_IMPORTED_PRE_STAGING`, up to `MAX_ENRICH_ITERATIONS = 200`), pre-matches accounts by normalized `account_identifier` (`>= 8` chars), and calls `secure_api_call`.
   * Sanitizes returned UUIDs against active dictionaries and checks `REQUIRED_STAGING_FIELDS` (`entity_id`, `category_id`, `responsible_id`, `contragent_from_id`, `contragent_to_id`, `account_id`, `type_id`, `currency_id`, `amount`, `operation_date`).
   * Forces `document_kind == "activity_history"` into `missing_fields` (`document_kind:activity_history`), routing those rows to `NEED_REVIEW`.
   * Complete rows are marked `REVIEWED` in `processing.pre_staging_transactions`, promoted to `audit.staging_transactions` (`PROMOTE_PRE_STAGING_TO_STAGING`), and updated to `POSTED`; parsing or runtime errors set `IMPORT_ERROR`.

---

## Prerequisites & Configuration

All database credentials and API keys are resolved via **`db_connection`** and **Vault** (`platform_meta.vault`)—no `.env` loading occurs on package import.

### Environment Variables (Optional Overrides)

| Variable | Default | Description |
| :--- | :--- | :--- |
| `RECEIPTS_DB_PROFILE` | `doc_ingress_hub_ledger` | Vault profile for PostgreSQL connection pool |
| `GEMINI_SECRET_PROFILE` | `doc_ingress_hub` | Vault profile containing `GEMINI_API_KEY` |
| `RECEIPTS_INPUT_DIR` | `./data/input` | Default directory for incoming files (supports `Important/` subfolder) |
| `RECEIPTS_TEMP_DIR` | `./data/temp` | Default staging directory during API processing |
| `RECEIPTS_OUTPUT_DIR` | `./data/output` | Default archive directory for completed files |

`pipeline/__main__.py` checks `GEMINI_API_KEY` and `GOOGLE_API_KEY` in Vault first, falling back to process environment variables if absent.

### Required System Libraries

* `libmagic` (required by `python-magic` for MIME type detection)
* Python packages: `psycopg[binary,pool]`, `google-genai`, `python-magic`, `Pillow`, `pypdf`

---

## Usage

### 1. Programmatic Invocation

```python
from datetime import datetime
from google import genai
from db_connection.vault_loader import get_secrets_for_project
from receipts_processor.config import GEMINI_SECRET_PROJECT, VAULT_PROJECT
from receipts_processor.pipeline import run_receipts_pipeline
from receipts_processor.prompt_manager import PROMPT_CONTENT

secrets = get_secrets_for_project(GEMINI_SECRET_PROJECT)
client = genai.Client(api_key=secrets["GEMINI_API_KEY"])
today_str = datetime.now().strftime("%Y-%m-%d")

run_receipts_pipeline(
    client=client,
    prompt_text=PROMPT_CONTENT,
    input_dir="/mnt/c/Personal/Projects/Ingress/receipts_income",
    temp_dir=f"/mnt/c/Personal/Projects/Archive_Buffer/{today_str}",
    output_dir="/mnt/c/Personal/Projects/ingress_storage/finance",
    db_profile=VAULT_PROJECT,
)
```

Pass `conn=<psycopg_conn>` instead of `db_profile` to reuse an existing connection from `db_connection.get_conn(...)`.

### 2. CLI Execution

```bash
cd ~/Projects/core
source venv/bin/activate

# Indexing only (DEFAULT_INPUT_DIR -> DEFAULT_TEMP_DIR)
RECEIPTS_DB_PROFILE=doc_ingress_hub_ledger python -m receipts_processor.indexer

# Full pipeline (index + extraction + archival + transaction enrichment)
RECEIPTS_DB_PROFILE=doc_ingress_hub_ledger GEMINI_SECRET_PROFILE=doc_ingress_hub python -m receipts_processor.pipeline
```

---

## Module Structure

```text
receipts_processor/
├── __init__.py                  # Registers SQL queries into QueryRegistry
├── config.py                    # Vault profile defaults, paths, extensions, and status constants
├── document_processor.py        # Receipt validation, legal entity lookup/creation, and receipt inserts
├── prompt_manager.py            # Builds PROMPT_CONTENT from promts/extraction/*.txt
├── status_manager.py            # Preloaded StatusRegistry cache for database status IDs
├── README.md
├── db_utils/
│   ├── __init__.py
│   └── db_queries.py            # Parameterized SQL queries registered in QueryRegistry
├── indexer/
│   ├── __init__.py
│   ├── __main__.py              # CLI entrypoint for input -> temp indexing
│   ├── files.py                 # Validation, hashing, BLOB compression, and file transfer helpers
│   └── runner.py                # Queue indexing loop (index_files)
├── pipeline/
│   ├── __init__.py
│   ├── __main__.py              # CLI entrypoint resolving GEMINI_API_KEY from Vault
│   ├── parsing.py               # JSON parsing, document_kind normalization, and receipt titles
│   └── runner.py                # Main orchestrator (run_receipts_pipeline)
├── transaction_enricher/
│   ├── __init__.py
│   ├── context.py               # Active dictionary loader, account identifier matcher, template lookup
│   └── runner.py                # Pre-staging enrichment loop and staging promotion
├── promts/
│   ├── extraction/
│   │   ├── base.txt
│   │   └── activity_history.txt
│   ├── enrichment/
│   │   └── base.txt
│   └── _archive/
└── regisrty/
    ├── versions.md
    └── version_updates.md
```

Folder names `promts/` and `regisrty/` match the current repository layout.

---

## Database Tables

### `processing`

* **`processing.source_files`** — File metadata, SHA-256 hashes, physical `file_path`, and lifecycle statuses (`READY_TO_SEND`, `PROCESSING`, `FINISHED`, `API_ERROR`, `NEEDS_REVIEW`, `REJECTED`, `UNREADABLE`, `SPLITED`, `DELETED`).
* **`processing.source_file_blobs`** — Compressed image/PDF payloads, MIME types, and compression metadata linked to `source_files`.
* **`processing.receipts`** — Extracted receipt JSON, `document_kind`, amounts, timestamps, descriptions, and legal entity links (`NEW`, `NO_TRANSACTION_FOUND`, `LINKED`, `INSUFFICIENT_DATA`, `UNREADABLE`, `REJECTED`).
* **`processing.transaction_templates`** — Active enrichment templates (`match_rule IS NOT NULL`) matched by account.
* **`processing.pre_staging_transactions`** — Transaction draft queue read in `IMPORTED` (`GET_NEXT_IMPORTED_PRE_STAGING`), updated with enriched fields (`UPDATE_PRE_STAGING_ENRICHED`), and transitioned across `NEED_REVIEW`, `REVIEWED`, `POSTED`, and `IMPORT_ERROR` (`UPDATE_PRE_STAGING_STATUS`).

### `audit`

* **`audit.staging_transactions`** — Target staging buffer populated from `processing.pre_staging_transactions` via `PROMOTE_PRE_STAGING_TO_STAGING` once all `REQUIRED_STAGING_FIELDS` pass and the row is marked `REVIEWED`.

### `dicts`

* **`dicts.legal_entities`** — Merchants/issuers deduplicated by `tax_number` (`UNVERIFIED` on auto-create).
* **`dicts.entities`**, **`dicts.dict_categories`**, **`dicts.contragents`**, **`dicts.accounts`**, **`dicts.responsibles`**, **`dicts.dict_types`** — Active (`ACTIVE`) reference data supplied to `transaction_enricher`.
* **`dicts.dict_statuses`** & **`dicts.dicts_currencies`** — Workflow status IDs and currency UUIDs.
