# db_connection

Shared PostgreSQL connection and Vault secrets layer for all projects under `~/Projects`.

Design principle: no module opens a database connection directly or reads raw `.env` files for secrets. All database access goes through pooled connections (`psycopg_pool.ConnectionPool`), and all credentials/API keys are resolved via Vault (`platform_meta`).

## Project Structure

- `README.md` — package documentation, architecture, usage notes, and LLM agent guidelines.
- `__init__.py` — public package exports (`get_conn`, `get_cursor`, `get_pool`).
- `config.py` — resolves connection settings (`DBConfig`) from Vault and legacy `.env` files, enforcing a non-empty `PGPASSWORD` (`ValueError` if missing).
- `connection.py` — manages `psycopg_pool.ConnectionPool` instances (one pool per project/profile), context managers `get_conn` / `get_cursor`, and clean `atexit` pool shutdown (`close_all_pools`) to prevent interpreter finalization errors in Python 3.14+.
- `provision.sh` — interactive script for provisioning PostgreSQL roles/databases and writing encrypted secrets into Vault.
- `vault_loader.py` — decrypts the DPAPI-protected master config (`vault.yaml.dpapi`) into memory and resolves own secrets (`vault.secrets`) plus shared access grants (`vault.secret_grants`) from the `platform_meta` database.
- `vault_crypto.py` — AES-256-GCM encryption and decryption helpers using the Vault master key.
- `vault_cli.py` — CLI utility for managing Vault projects, secret keys, cross-project access grants (`grant`), and DPAPI hardware protection (`protect-dpapi`).

## Credentials & Access Architecture

We use a two-tier cryptographic architecture with **hardware-bound master key protection** and **decoupled access entities**:
1. **Master Key Protection (Windows DPAPI / TPM):** The master configuration is stored encrypted on disk at `~/Projects/secure_folder/vault.yaml.dpapi` (mode `0600`). At runtime, `vault_loader.py` invokes PowerShell `ProtectedData.Unprotect` (`DataProtectionScope.CurrentUser`) via `stdin`/`stdout` to decrypt the master key directly into process memory (`_YAML_CACHE`) without writing plaintext to disk and without requiring interactive PIN prompts for background workers.
2. **Database Secret Encryption (AES-256-GCM):** Individual credentials and external API keys are stored encrypted in the `platform_meta` database (`vault` schema) with contextual AAD (`<project>:<key>:<key_version>`).

> **CRITICAL DISASTER RECOVERY REQUIREMENT:** Because `vault.yaml.dpapi` is cryptographically bound to the current Windows user account and motherboard hardware, reinstalling Windows or replacing hardware will make `vault.yaml.dpapi` permanently unreadable. Always maintain an offline backup copy of the decrypted `vault.yaml` (`vault_backup.yaml`) on secure removable media.

### 1. Database Tables & Security Model (`platform_meta.vault`)
- `vault.projects` — registered project/profile metadata.
- `vault.secrets` — encrypted primary secrets (`project`, `key`, `ciphertext`, `key_version`).
- `vault.secret_grants` — cross-project access references (`grantee_project`, `secret_key` -> `source_project`, `source_key`) allowing one-to-many sharing without duplicating passwords or API keys.
- `vault.audit_log` — audit trail for secret writes, project creation, and grant operations.

Database Roles:
- `vault_admin`: Used ONLY by `vault_cli.py`. Can create projects, write secrets, and issue grants.
- `vault_reader`: Used by applications via `vault_loader.py`. Read-only access (`SELECT`) to `vault.secrets` and `vault.secret_grants`.

### 2. Shared Access Entities & Grants (`vault.secret_grants`)
To prevent credential duplication and simplify key rotation:
1. **Shared API keys & hashes** are stored once in dedicated resource entities (e.g., `gemini_api` -> `GEMINI_API_KEY`, `openai_api` -> `OPENAI_API_KEY`, `wg_easy` -> `WG_EASY_PASSWORD_HASH`) and granted to consumer profiles (`cto`, `doc_ingress_hub`, etc.).
2. **Shared DB roles** store `PGUSER` and `PGPASSWORD` once in their primary profile (e.g., `cto` for `ledger`), while secondary database profiles (e.g., `cto_household` for `household`) store only `PGHOST`, `PGPORT`, `PGDATABASE` and reference `PGUSER`/`PGPASSWORD` via `grant`.
3. **Resolution priority in `get_secrets_for_project(project)`:**
   - First loads keys resolved via `vault.secret_grants` (decrypted using the source project's AAD).
   - Then overlays own keys from `vault.secrets` (local keys override grants if both exist).

### 3. Legacy Projects (Fallback)
If a project is not found in the Vault DB, `config.py` falls back to reading:
`~/Projects/secure_folder/vpn-dmitry-lab/.env.<project>`

Resolution order for each setting:
1. Vault DB (`vault.secrets` + `vault.secret_grants`)
2. Project-prefixed variable from `.env` or environment, e.g. `HOUSEHOLD_PGHOST`
3. Unprefixed variable from `.env` or environment, e.g. `PGHOST`
4. Built-in default (for non-secret fields like `localhost`, `5432`, or `dbname = project`)

## Usage

```python
import os
from db_connection import get_cursor, get_conn
from db_connection.vault_loader import get_secrets_for_project

# 1. Database access (auto-commit on exit, rollback on exception, pools closed via atexit)
with get_cursor("cto") as cur:
    cur.execute("SELECT now()")
    print(cur.fetchone())

# 2. Access a second database using a secondary Vault profile
with get_cursor("cto_household") as cur:
    cur.execute("SELECT 1")

# 3. Connection without auto-commit (e.g., for api_manager.service.secure_api_call)
with get_conn("cto") as conn:
    ...

# 4. External API secrets (transparently resolves both own secrets and grants)
GEMINI_API_KEY = (
    get_secrets_for_project("cto").get("GEMINI_API_KEY")
    or os.getenv("GEMINI_API_KEY", "")
)
```

## Onboarding & Access Management Runbook

### 1. Provision PostgreSQL Role
Use `psql -c` flags (avoid `<<EOF` heredocs when interactive password input is required):

```bash
DB_PASS=$(openssl rand -base64 24)

psql -h localhost -U postgres -d <target_db> -v ON_ERROR_STOP=1 \
  -c "CREATE USER <role_name> WITH PASSWORD '$DB_PASS';" \
  -c "GRANT CONNECT ON DATABASE <target_db> TO <role_name>;" \
  -c "GRANT USAGE ON SCHEMA <schema_name> TO <role_name>;" \
  -c "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA <schema_name> TO <role_name>;" \
  -c "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA <schema_name> TO <role_name>;"
```

### 2. Register Project & Store Primary Credentials
Run from `~/Projects/core` with the virtual environment activated:

```bash
python -m db_connection.vault_cli create-project --project <vault_profile> --db-name <target_db>
python -m db_connection.vault_cli set --project <vault_profile> --key PGHOST --value localhost
python -m db_connection.vault_cli set --project <vault_profile> --key PGPORT --value 5432
python -m db_connection.vault_cli set --project <vault_profile> --key PGDATABASE --value <target_db>
python -m db_connection.vault_cli set --project <vault_profile> --key PGUSER --value <role_name>
python -m db_connection.vault_cli set --project <vault_profile> --key PGPASSWORD --value "$DB_PASS"
unset DB_PASS
```

### 3. Storing External API Keys Safely (Operator Responsibility)
Do **not** use interactive hidden terminal prompts (`getpass`) or manual clipboard pasting into raw prompts when onboarding long external keys or hashes (especially bcrypt hashes containing `$` characters).

Instead, use one of two deterministic methods:
- **Method A (Inline command with leading space):** Pass `--value '...'` in single quotes with a **leading space** so `bash` (`HISTCONTROL=ignorespace`) does not log the command to `~/.bash_history`:
  ```bash
  # Note the leading space before `python`
   python -m db_connection.vault_cli set --project openai_api --key OPENAI_API_KEY --value 'sk-...'
  ```
- **Method B (Import from a temporary file):** Ask the operator to place the secret in a temporary file (either raw value or prefixed as `KEY=value` / `key:value`), import it via Python `.strip().removeprefix(...)`, verify the decrypted length/prefix, and immediately delete the plaintext file (`rm -fv`).

> **Operator Responsibility Disclaimer:** The human operator bears full responsibility for the structure, formatting, prefix accuracy, file path, and secure deletion of any temporary secret files or inline values provided during onboarding. LLM agents must never guess, fabricate, or assume secret file formats without explicit operator confirmation.

### 4. Grant Access to Shared Secrets or Roles (One-to-Many)
Instead of duplicating keys across projects, issue grants to existing secret entities:

```bash
# Grant shared API keys / hashes to a project
python -m db_connection.vault_cli grant --to <vault_profile> --from gemini_api --key GEMINI_API_KEY
python -m db_connection.vault_cli grant --to <vault_profile> --from openai_api --key OPENAI_API_KEY
python -m db_connection.vault_cli grant --to <vault_profile> --from wg_easy --key WG_EASY_PASSWORD_HASH

# Grant existing DB role credentials to a secondary database profile
python -m db_connection.vault_cli grant --to <secondary_profile> --from <primary_profile> --key PGUSER
python -m db_connection.vault_cli grant --to <secondary_profile> --from <primary_profile> --key PGPASSWORD

# Verify secrets and active grants (shown as '-> source_project.source_key')
python -m db_connection.vault_cli list --project <vault_profile>
```

### 5. Master Key Hardware Sealing & Offline Backup
- **Seal plaintext `vault.yaml` into Windows DPAPI/TPM (`vault.yaml.dpapi`):**
  ```bash
  python -m db_connection.vault_cli protect-dpapi
  ```
- **Export offline backup to removable media (e.g., USB drive `D:\`):**
  ```bash
  python3 -c 'import subprocess; from db_connection.vault_loader import unprotect_dpapi_file, VAULT_YAML_DPAPI; yaml_txt = unprotect_dpapi_file(VAULT_YAML_DPAPI); subprocess.run(["powershell.exe", "-NoProfile", "-Command", "[IO.File]::WriteAllText(\"D:\\vault_backup.yaml\", [Console]::In.ReadToEnd())"], input=yaml_txt, text=True, check=True); print("Backup saved to D:\\vault_backup.yaml")'
  ```
- **Disaster Recovery (after Windows reinstall or hardware change):**
  1. Restore `vault_backup.yaml` from removable media to `~/Projects/secure_folder/vault.yaml` (`chmod 600`).
  2. Run `python -m db_connection.vault_cli protect-dpapi` to re-bind the master key to the new hardware/user context and remove the plaintext file.

---

## Instructions for LLM Agents & Code Generation

When writing, refactoring, or debugging code across any repository under `~/Projects`, LLM assistants MUST follow these rules:

1. **Never use `psycopg2` or raw `psycopg.connect`:** Always import `get_conn` or `get_cursor` from `db_connection`. Never import `core.db_utils.db_access`.
2. **Never load `.env` files for secrets:** Do not use `python-dotenv` (`load_dotenv`) to read API keys or DB passwords. Always resolve secrets via `get_secrets_for_project("<vault_profile>")` from `db_connection.vault_loader`.
3. **Never write plaintext `vault.yaml` to disk:** Always rely on `load_vault_config()` / `get_secrets_for_project()`, which decrypt `vault.yaml.dpapi` directly in memory. Never propose PIN-based manual unsealing or storing unencrypted master keys on local drives.
4. **Never rely on interactive terminal secret pasting:** When guiding an operator to add a new secret to Vault, provide an inline command with a leading space and single quotes (`'...'`) or offer to read from an operator-specified temporary file with explicit prefix handling, reminding the operator of their responsibility for file structure and cleanup.
5. **Never manipulate `sys.path`:** `core` is installed as an editable package (`pip install -e ~/Projects/core`). Use direct top-level imports (`from db_connection import ...`, `from api_manager.service import ...`).
6. **Never duplicate shared secrets in Vault:**
   - When onboarding a new service that needs external keys (`GEMINI_API_KEY`, `OPENAI_API_KEY`, `WG_EASY_PASSWORD_HASH`), issue a `grant` from the shared entity (`gemini_api`, `openai_api`, `wg_easy`) instead of writing a duplicate copy into the project's profile.
   - When an existing PostgreSQL user needs access to an additional database, create a `<user>_<dbname>` profile with `PGHOST`, `PGPORT`, `PGDATABASE`, and use `vault_cli grant` to link `PGUSER` and `PGPASSWORD` from the user's primary profile.
7. **Respect Profile-to-Database 1:1 Mapping:** Each Vault profile maps to a single `PGDATABASE`. If a script queries both `ledger` and `household`, open two separate context managers (`with get_cursor("cto") as cur_ledger:` and `with get_cursor("cto_household") as cur_house:`).
8. **Transaction & Pool Lifecycle Safety:** When passing a pooled connection from `get_conn(profile)` into long-running loops (such as CLI chats or batch workers), always call `conn.rollback()` inside `except` blocks before continuing the loop to prevent `InFailedSqlTransaction` errors. Do not manually close shared module pools unless shutting down; `connection.py` handles clean shutdown automatically via `atexit.register(close_all_pools)`.

### Onboarding Pitfalls

- **Activate `~/Projects/core/venv` first:** Ubuntu does not ship `python` by default; activate `venv` (no leading dot) before running `vault_cli` or verification snippets.
- **Verify database, schema, and tables before `GRANT`:** Check `\dn` and `\dt <schema>.*` in `<target_db>` first. A multi-table `GRANT` fails atomically if even one table does not exist yet; re-grant sequences (`ALL SEQUENCES`) or set `ALTER DEFAULT PRIVILEGES` when new tables are added later.
- **Never paste `psql` and `vault_cli` in one block:** Interactive `psql` password prompts consume pasted lines below them. Run `psql` first, wait for the shell prompt, keep `DB_PASS` in the same shell, then run `vault_cli`.
- **Chain `vault_cli` commands with `&&`:** Stops on the first error instead of unsetting `DB_PASS` after a failed write. If the project already exists, rerun starting from `PGHOST`.
- **Separate `ValueError: Missing PGPASSWORD` from Vault/DPAPI errors:** If this error appears without a DPAPI or DB traceback, decryption worked and the key is missing. Confirm with `vault_cli list --project <vault_profile>`: `(no secrets)` means writes never ran; keys present there but `[]` from `get_secrets_for_project()` points to `vault_reader` permissions or AAD/decryption.
