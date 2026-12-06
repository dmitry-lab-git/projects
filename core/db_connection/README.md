# db_connection

Shared PostgreSQL connection layer for all projects under `~/Projects`[cite: 3].

Design principle: no module opens a database connection directly.
All database access goes through this package. A connection pool is
created once per project and reused for the lifetime of the process[cite: 3].

## Project Structure

- `README.md` — package documentation, architecture, and usage notes[cite: 3].
- `__init__.py` — public package exports (`get_conn`, `get_cursor`, `get_pool`)[cite: 3].
- `config.py` — resolves connection settings (`DBConfig`) from Vault and legacy `.env` files, enforcing a non-empty `PGPASSWORD` (`ValueError` if missing)[cite: 3].
- `connection.py` — manages `psycopg_pool.ConnectionPool` instances (one pool per project/profile) and context managers `get_conn` / `get_cursor`[cite: 3].
- `provision.sh` — interactive script for provisioning PostgreSQL roles/databases and writing encrypted secrets into Vault[cite: 3].
- `vault_loader.py` — reads and decrypts project secrets from the `platform_meta` database (`vault` schema)[cite: 3].
- `vault_crypto.py` — AES-GCM encryption and decryption helpers using the Vault master key[cite: 3].
- `vault_cli.py` — CLI utility for managing Vault projects and secret keys[cite: 3].

## Credentials Architecture

We use a hybrid approach. New projects store credentials encrypted in the
`platform_meta` database. Legacy projects still use `.env` files until
they are migrated[cite: 3].

### 1. New Projects (Vault)
Credentials are stored in `platform_meta` DB (schema `vault`). They are
encrypted using AES-GCM with a master key stored in:
`~/Projects/secure_folder/vault.yaml`[cite: 3]

Security Model:
- `vault_admin`: Used ONLY by `vault_cli.py`. Can create projects and modify secrets[cite: 3].
- `vault_reader`: Used by applications. Read-only access. Cannot modify secrets[cite: 3].

### 2. Legacy Projects (Fallback)
If a project is not found in the Vault DB, `config.py` falls back to reading:
`~/Projects/secure_folder/vpn-dmitry-lab/.env.<project>`[cite: 3]

Example `.env.household`:
```env
HOUSEHOLD_PGHOST=localhost
HOUSEHOLD_PGPORT=5432
HOUSEHOLD_PGDATABASE=household
HOUSEHOLD_PGUSER=postgres
HOUSEHOLD_PGPASSWORD=***
```[cite: 3]

Resolution order for each setting:
1. Vault DB (if project exists there)[cite: 3]
2. Project-prefixed variable from `.env` or environment, e.g. `HOUSEHOLD_PGHOST`[cite: 3]
3. Unprefixed variable from `.env` or environment, e.g. `PGHOST`[cite: 3]
4. Built-in default (for non-secret fields like `localhost`, `5432`, or `dbname = project`)[cite: 3]

Note on `PGPASSWORD`: there is no silent empty-password default. If `PGPASSWORD`
is missing in Vault and environment variables, `get_config(project)` raises
`ValueError` so a connection pool is not opened without credentials[cite: 3].

## Usage

```python
from db_connection import get_cursor, get_conn

# Read query, auto-commit on context exit
with get_cursor("household") as cur:
    cur.execute("SELECT now()")
    print(cur.fetchone())

# Different project, different database, different pool
with get_cursor("traffic_tracker") as cur:
    cur.execute("SELECT 1")
```[cite: 3]

Semantics:
- `get_cursor(project)` yields a cursor, commits on successful exit,
  rolls back on exception, and returns the connection to the pool[cite: 3].
- `get_conn(project)` yields a connection without automatic commit[cite: 3].
- If a logical/API project name differs from the Vault profile name, resolve
  the Vault profile explicitly in the caller before calling `get_cursor` /
  `ping_project`[cite: 3].

## Integration with External Projects

Because `pyproject.toml` packages `db_connection` as a top-level package
(`include = ["db_connection*"]`), install it into your project's virtual
environment as editable[cite: 3]:

1. Ensure `~/Projects/core/pyproject.toml` exists[cite: 3].
2. Activate your project's venv and install `core`:
   ```bash
   source ~/Projects/<your_project>/.venv/bin/activate
   pip install -e ~/Projects/core
   ```[cite: 3]

## Application & External API Secrets

For external service keys or application secrets stored in `vault.secrets`,
use `get_secrets_for_project(project)` from `db_connection.vault_loader`
with a fallback to environment variables[cite: 3]:

```python
import os
from db_connection.vault_loader import get_secrets_for_project

GEMINI_API_KEY = (
    get_secrets_for_project("doc_ingress_hub").get("GEMINI_API_KEY")
    or os.getenv("GEMINI_API_KEY", "")
)

## Onboarding a New Project / Service (Quick Runbook)

### 1. Generate Password & Configure PostgreSQL Role

Connect via TCP (`-h localhost`) to avoid WSL `sudo` password prompts, and store the password in a shell variable so it never hits `~/.bash_history`:

```bash
DB_PASS=\$(openssl rand -base64 24)

psql -h localhost -U postgres -d <target_db> -v ON_ERROR_STOP=1 <<EOF
CREATE USER <role_name> WITH PASSWORD '\$DB_PASS';
GRANT CONNECT ON DATABASE <target_db> TO <role_name>;

-- Grant schema usage and table permissions
GRANT USAGE ON SCHEMA <schema_name> TO <role_name>;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE <schema_name>.<table_name> TO <role_name>;

-- Required if tables use SERIAL / BIGSERIAL columns
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA <schema_name> TO <role_name>;
EOF
```

### 2. Register Project and Credentials in Vault

Run from `~/Projects/core` with the virtual environment activated:

```bash
# 1. Register project metadata (optional if using `set` directly)
python -m db_connection.vault_cli create-project --project <vault_profile> --db-name <target_db>

# 2. Store connection parameters
python -m db_connection.vault_cli set --project <vault_profile> --key PGHOST --value localhost
python -m db_connection.vault_cli set --project <vault_profile> --key PGPORT --value 5432
python -m db_connection.vault_cli set --project <vault_profile> --key PGDATABASE --value <target_db>
python -m db_connection.vault_cli set --project <vault_profile> --key PGUSER --value <role_name>
python -m db_connection.vault_cli set --project <vault_profile> --key PGPASSWORD --value "\$DB_PASS"

# 3. Clear password variable and verify
unset DB_PASS
python -m db_connection.vault_cli list
```

> **Note:** Always pass `<vault_profile>` (not the raw database name) to `get_cursor("<vault_profile>")` when the Vault profile name differs from `PGDATABASE` (e.g., `get_cursor("doc_ingress_hub")` for `household` and `get_cursor("doc_ingress_hub_ledger")` for `ledger`).
