# API Manager — Resilient LLM Gateway, Quota Gatekeeper & Audit Proxy

**Module Location:** `core/api_manager`
**Primary Entry Point:** `api_manager.service.secure_api_call`
**Database Schema:** `processing` (`api_requests_log`, `api_request_blobs_cache`, `api_blocked_models`, `source_extractions`)
**Core Dependencies:** `google-genai`, `google-api-core`, `psycopg` (v3), `rich`, `db_connection`

---

## 1. Purpose & Architectural Role

`api_manager` is a centralized, database-synchronized **AI Gateway and Rate-Limit Proxy** engineered to govern all LLM interactions across the ecosystem (`doc_ingress_hub`, `receipts_processor`, `si_connection`, interactive interfaces, and analytical background workers).

Rather than allowing decoupled scripts to invoke the Gemini API independently—which leads to `429 Too Many Requests` bans, uncoordinated token consumption, and silent data loss—`api_manager` enforces:
* **Sliding-Window Rate Limiting (`RPM` / `TPM` / `RPD`)** synchronized against PostgreSQL `clock_timestamp()` and Pacific Time (`America/Los_Angeles`) daily quota resets
* **Multi-Layer Defense (`api_defend.py`)** combining in-memory storm detection, historical anomaly analysis, database load protection, and automated circuit breaking
* **Media Path Security (`media_manager.py`)** restricting binary file reads strictly to a whitelisted set of directories (`ALLOWED_DIRS`) and enforcing a 20 MB payload cap
* **Full Lifecycle Auditing (`db_utils.py`)** persisting prompt weights, token consumption, latency (`duration_ms`), binary caches, and normalized error states in PostgreSQL via `db_connection`

---

## 2. Three-Stage Execution Pipeline (`service.py`)

Every call routed through `secure_api_call(...)` executes a deterministic three-stage lifecycle (preceded by a once-per-session `CLEANUP_OLD_BLOBS` cache sweep and a live `reload_config()` refresh).

### Stage 1: System Validation & Media Guard (`_stage_validation`)
Executed via `validate_system_state(...)` in `api_utils/api_defend.py`:
1. **Pre-Flight Token Counting:** Queries `client.models.count_tokens` separately for text and attached media (`types.Part`) to calculate exact `input_tokens` and enforce `DEFAULT_MAX_PROMPT_WEIGHT`
2. **Media Security Check:** Validates file existence, read permissions, size (`<= 20 MB`), MIME type (`.jpg`, `.png`, `.webp`, `.pdf`, `.csv`, `.txt`), and directory containment against `ALLOWED_DIRS`
3. **Storm & Overload Sensors:** Checks both the in-memory `SystemHealthMonitor` (max 10 events / 60s) and database-wide request volume (`CHECK_LOAD`, `CHECK_REQUEST_COUNT`)
4. **Historical Health & Circuit Breaker:** Scans `processing.api_requests_log` over the past hour (`GET_HEALTH_STATS`) for quota breach signatures and checks `processing.api_blocked_models` for active bans
5. **Zombie Request Cleanup:** Transitions stale `PENDING` requests to `TIMEOUT` (after 10 min) or `ABANDONED` (after 24 hours)
6. **Internal & External Quota Gatekeeping:** Computes real-time global and per-model usage via `GET_METRICS_REPORT` using `clock_timestamp()` and puts the worker to sleep for the exact remaining sliding-window duration (`global_rpm_wait_sec + 1s`) when limits are reached
7. **Live Diagnostic Panel:** Renders a Rich terminal dashboard (`display_report`) showing pass/fail states and percentage utilization across all limits

### Stage 2: Model Selection & Rotation (`_stage_rotation`)
* Supports pinned execution (`USE_STATIC_MODEL = True`, defaulting to `gemini-3.1-flash-lite`) or dynamic priority-based fallback (`check_actual_model` / `model_rotation`) across `ALLOWED_MODELS` (`gemini-3.5-flash`, `gemini-3.1-flash-lite`, `gemini-2.5-flash-lite`, `gemini-2.5-flash`, `gemma-4-31b`) when daily quotas (`RPD`) are exhausted or a model is circuit-broken.

### Stage 3: Audited Execution & Retry Engine (`_stage_execution`)
1. Registers the parent extraction target (`ENSURE_SOURCE_EXTRACTION`) and inserts a `PENDING` audit row into `processing.api_requests_log` (`LOG_START`), returning `request_id`
2. Persists the binary attachment into `processing.api_request_blobs_cache` (`INSERT_BLOB`, retained for 3 days)
3. Executes `client.models.generate_content` inside `execute_with_retry(...)`:
   * On success: extracts `candidates_token_count`, computes `duration_ms`, commits `FINISHED` status via `LOG_FINISH` (halting via `SystemExit` if DB persistence fails to prevent silent data loss), and applies `PACING_DELAY` via a Rich progress timer
   * On error: delegates to `ExceptionHandler.handle(...)` to determine retryability, sleep backoff, and database status mapping

---

## 3. Domain Exception Hierarchy (`exceptions.py`)

Raw `google.api_core.exceptions` and Python network errors are normalized into typed `SecureAPIError` subclasses mapped to `dicts.dict_statuses` (`entity_type = 'api_requests'`):

| Exception Class | Upstream Error / Condition | Retryable | DB `status_key` |
| :--- | :--- | :---: | :--- |
| `ClientValidationError` | Invalid arguments or `ALLOWED_DIRS` security violation | No | `ABANDONED` |
| `RateLimitError` | `TooManyRequests` (429) or transient per-minute `ResourceExhausted` | Yes | `ERROR_RETRY` |
| `QuotaExhaustedError` | `ResourceExhausted` with daily (`RPD`) quota markers | No | `ERROR_QUOTA` |
| `ContentPolicyViolationError` | `InvalidArgument` (400) with safety/policy block markers | No | `ERROR_SAFETY` |
| `SecureAPIError` (Timeout) | `DeadlineExceeded` (504), `GatewayTimeout`, or Python `TimeoutError` | Yes | `TIMEOUT` |
| `ProviderError` | `InternalServerError` (500) or `ServiceUnavailable` (503) | Yes | `ERROR_GENERIC` |

---

## 4. Database Schema Integration (`processing`)

`api_manager` relies on four tables inside the `processing` schema:

* **`processing.source_extractions`:** Parent registry linking external `source_uuid` entities (e.g., `source_files.id` or session IDs) to a `target_name` (`doc_triage`, `receipts`, `technical`)
* **`processing.api_requests_log`:** Full audit ledger storing `source_id`, `model_family`, `model_version`, `prompt_text`, `file_meta` (`jsonb`), `input_tokens`, `output_tokens`, `response_text`, `duration_ms`, `status_id`, and `error_message`
* **`processing.api_request_blobs_cache`:** Temporary binary store (`request_id`, `file_data bytea`) automatically purged after 3 days (`CLEANUP_OLD_BLOBS`)
* **`processing.api_blocked_models`:** Circuit-breaker state table storing `model_name` and `blocked_until` timestamps

---

## 5. Configuration, Secrets & Hot Reloading

* **`settings.txt` (Hot-Reloaded on Every Call):** Controls `GLOBAL_RPM_LIMIT`, `GLOBAL_RPD_LIMIT`, `GLOBAL_TPM_LIMIT`, `PACING_DELAY`, `DEFAULT_MAX_PROMPT_WEIGHT`, and `DEFAULT_MAX_RETRIES`. Changes take effect immediately without restarting active pipelines
* **`models_config.json`:** Defines `ALLOWED_MODELS` and per-model rate caps (`max_rpm`, `max_tpm`, `max_rpd`, `priority`)
* **Secrets (Vault / `platform_meta`):** API keys (`GEMINI_API_KEY`) and database credentials are stored encrypted in the `platform_meta` database (`vault` schema) using the master key at `~/Projects/secure_folder/vault.yaml`, and retrieved via `db_connection.vault_loader.get_secrets_for_project(...)` with fallback to environment variables
* **Media Whitelist (`api_utils/media_manager.py`):** Explicitly restricts file ingestion to `/home/fujitsu-u745/Projects/{data,uploads,Ledger}`, `core/photo_processor/ai_input`, `/mnt/c/Personal/Projects/Ingress`, and `/mnt/c/Personal/Projects/Archive_Buffer`

---

## 6. Module Structure

```text
core/api_manager/
├── __init__.py
├── config.py                  # Rich traceback setup, models loader & hot-reload hooks
├── service.py                 # Entry point (secure_api_call) & 3-stage pipeline
├── exceptions.py              # Domain exceptions & Google SDK error mapper
├── models_config.json         # Model whitelist & RPM/TPM/RPD rate definitions
├── settings.txt               # Live-tunable global pacing & retry thresholds
├── api_utils/
│   ├── api_defend.py          # Multi-layer validation, quota gatekeeper & Rich report
│   ├── api_utils.py           # Retry engine, countdown UI, PT reset clock & rotation
│   └── media_manager.py       # Path security guard (ALLOWED_DIRS) & Part builder
├── db_utils/
│   ├── db_queries.py          # Parameterized SQL queries (clock_timestamp sliding windows)
│   └── db_utils.py            # Request logging, BLOB caching & health metric queries
├── registry/                  # Internal registries
└── README.md                  # Module documentation
```

---

## 7. Practical Integration Guide for New Modules

### 7.1. Package Installation & Imports
`core` is packaged via `pyproject.toml` and installed in editable mode inside each project's virtual environment (`pip install -e ~/Projects/core`). Do not manipulate `sys.path` manually; import `api_manager` and `db_connection` directly as top-level packages.

### 7.2. Thin Caller Pattern & Responsibilities
* **In `api_manager`:** token counting, quota checks, circuit breaking, retry/pacing delays, audit logging into `processing`, and model invocation happen inside `secure_api_call`
* **In the calling module (e.g., `receipts_processor`, `si_connection`):** resolve `GEMINI_API_KEY` from Vault, build `prompt_text` (including conversation history when running a multi-turn chat), manage session state and `source_uuid`, pass `client`, `conn`, `prompt_text`, `source_uuid`, `model_name`, and `target_name` into `secure_api_call`, and handle returned text or exceptions
* **Avoid duplication:** do not reimplement `RPM`/`TPM`/`RPD` tracking, direct queries to `processing` tables, or manual `.env` loading

### 7.3. Secrets & Connection Pool Lifecycle
* **API Key:** Retrieve `GEMINI_API_KEY` using `get_secrets_for_project("<vault_profile>")` from `db_connection.vault_loader` (falling back to `os.getenv("GEMINI_API_KEY")`) before instantiating `genai.Client(api_key=api_key)`.
* **PostgreSQL Connection:** Obtain a pooled `psycopg` (v3) connection via `with get_conn("<vault_profile>") as conn:` from `db_connection`. `secure_api_call` uses the passed `conn` and does not manage its pool lifecycle—`get_conn(...)` handles rollback on exceptions and automatically returns the connection to the pool upon exiting the context block.
* **Stateless Turns:** `secure_api_call` is stateless across turns and does not store chat history; callers must assemble prior messages and the current user input into `prompt_text`, and assign an appropriate `source_uuid` (e.g., `file_uuid` per file in a batch pipeline or a session UUID per chat session) and `target_name` (default `"technical"`).

### 7.4. `secure_api_call` Signature, Return Value & Errors
```python
secure_api_call(
    client,
    prompt_text,
    conn,
    source_uuid,
    model_name="gemini-3.1-flash-lite",
    target_name="technical",
    file_path=None,
)
```

* `client` — initialized `google.genai.Client` instance
* `prompt_text` — prompt string sent to the model
* `conn` — active `psycopg` connection obtained from `db_connection.get_conn(...)`
* `source_uuid` — string identifier of the source entity or session
* `model_name` — requested model name (defaults to `"gemini-3.1-flash-lite"`; pinned if static model mode is active in `api_manager`)
* `target_name` — extraction target in `processing.source_extractions` (defaults to `"technical"`)
* `file_path` — optional path inside `ALLOWED_DIRS` (defaults to `None`)

**Return value:** returns the generated response text (`str | None`), which may be empty/`None` if no text payload is returned.

**Errors:** raises `SecureAPIError` subclasses (`ClientValidationError`, `RateLimitError`, `QuotaExhaustedError`, `ContentPolicyViolationError`, `ProviderError`, timeout `SecureAPIError`) or `SystemExit` if committing `FINISHED` status to the audit log fails.

---

## 8. Usage Examples

### 8.1. Standalone Call with Vault Secrets & `db_connection` Pool
```python
import os
import uuid
from google import genai

from api_manager.service import secure_api_call
from db_connection import get_conn
from db_connection.vault_loader import get_secrets_for_project

VAULT_PROFILE = "receipts_processor"

api_key = (
    get_secrets_for_project(VAULT_PROFILE).get("GEMINI_API_KEY")
    or os.getenv("GEMINI_API_KEY")
)
if not api_key:
    raise RuntimeError(f"GEMINI_API_KEY is not set in Vault ('{VAULT_PROFILE}') or environment")

client = genai.Client(api_key=api_key)

with get_conn(VAULT_PROFILE) as conn:
    response_text = secure_api_call(
        client=client,
        prompt_text="Summarize the key points of this prompt.",
        conn=conn,
        source_uuid=str(uuid.uuid4()),
        model_name="gemini-3.1-flash-lite",
        target_name="technical",
    )
    print(response_text)
```

### 8.2. Call with Media Attachment (`file_path`)
```python
with get_conn(VAULT_PROFILE) as conn:
    response_text = secure_api_call(
        client=client,
        prompt_text="Analyze this document and return structured JSON.",
        conn=conn,
        source_uuid="16bb8b7f-ef83-4eef-b4d2-0ecda4ae6f8d",
        model_name="gemini-3.1-flash-lite",
        target_name="doc_triage",
        file_path="/mnt/c/Personal/Projects/Archive_Buffer/2026-11-11/sample.jpg",
    )
```
