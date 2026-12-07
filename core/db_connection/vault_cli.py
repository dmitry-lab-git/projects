"""
CLI для управления секретами в vault.secrets, кросс-проектными доступами (grant)
и аппаратной защитой мастер-конфигурации через Windows DPAPI / TPM.

Команды:
    set            — положить секрет (project, key, value) в vault.secrets
    list           — показать ключи и гранты проекта (без расшифровки)
    get            — показать расшифрованное значение (для отладки)
    create-project — зарегистрировать проект в vault.projects
    grant          — выдать доступ к существующему секрету другому проекту
    protect-dpapi  — зашифровать vault.yaml в vault.yaml.dpapi через Windows DPAPI и удалить оригинал
"""

from __future__ import annotations

import argparse
import base64
import getpass
import os
import secrets
import subprocess
import sys

import psycopg

from .vault_crypto import decrypt, encrypt, make_aad
from .vault_loader import (
    VAULT_YAML,
    VAULT_YAML_DPAPI,
    clear_cache,
    load_vault_config,
)


# ---------- bootstrap ----------

def load_vault_yaml() -> dict:
    active_file = VAULT_YAML_DPAPI if VAULT_YAML_DPAPI.exists() else VAULT_YAML
    if not active_file.exists():
        sys.exit(f"vault config not found: {active_file}")
    st = active_file.stat()
    if (st.st_mode & 0o777) != 0o600:
        sys.exit(f"{active_file} has mode {oct(st.st_mode & 0o777)}, expected 0600")
    cfg = load_vault_config()
    if not cfg:
        sys.exit(f"failed to load vault config from {active_file}")
    return cfg


def get_active_key(vault: dict) -> tuple[int, bytes]:
    mk = vault["master_key"]
    version = int(mk["active_version"])
    keys = mk["keys"]
    if version not in keys and str(version) not in keys:
        sys.exit(f"active_version={version} missing in master_key.keys")
    b64 = keys.get(version) or keys.get(str(version))
    return version, base64.b64decode(b64)


def connect_meta(vault: dict, admin: bool = False) -> psycopg.Connection:
    if admin:
        m = vault.get("meta_admin_db")
        if not m:
            sys.exit("meta_admin_db not found in vault config — required for write operations")
    else:
        m = vault["meta_db"]

    return psycopg.connect(
        host=m["host"], port=m["port"], dbname=m["dbname"],
        user=m["user"], password=m["password"],
    )


# ---------- commands ----------

def cmd_set(args) -> int:
    vault = load_vault_yaml()
    version, master_key = get_active_key(vault)

    if args.value is not None and args.generate:
        sys.exit("--value and --generate are mutually exclusive")

    if args.generate:
        value = secrets.token_urlsafe(32)
        print(f"generated value for {args.project}.{args.key}: {value}")
    elif args.value is not None:
        value = args.value
    else:
        value = getpass.getpass(f"value for {args.project}.{args.key}: ")
    if not value:
        sys.exit("empty value")

    aad = make_aad(args.project, args.key, version)
    blob = encrypt(master_key, value.encode("utf-8"), aad)

    with connect_meta(vault, admin=True) as conn, conn.cursor() as cur:
        cur.execute("""
            INSERT INTO vault.secrets
                (project, key, ciphertext, key_version, updated_at)
            VALUES (%s, %s, %s, %s, now())
            ON CONFLICT (project, key) DO UPDATE
               SET ciphertext  = EXCLUDED.ciphertext,
                   key_version = EXCLUDED.key_version,
                   updated_at  = now()
        """, (args.project, args.key, blob, version))
        cur.execute("""
            INSERT INTO vault.audit_log
                (project, key, action, actor, success)
            VALUES (%s, %s, 'write', %s, true)
        """, (args.project, args.key, f"{os.getenv('USER', 'unknown')}:{os.uname().nodename}"))
        conn.commit()

    clear_cache()
    print(f"set {args.project}.{args.key} (key_version={version})")
    return 0


def cmd_list(args) -> int:
    vault = load_vault_yaml()
    with connect_meta(vault) as conn, conn.cursor() as cur:
        cur.execute("""
            SELECT project, key, key_version::text AS info, updated_at
              FROM vault.secrets
             WHERE (%s::text IS NULL OR project = %s)
            UNION ALL
            SELECT grantee_project AS project,
                   secret_key AS key,
                   '-> ' || source_project || '.' || source_key AS info,
                   created_at AS updated_at
              FROM vault.secret_grants
             WHERE (%s::text IS NULL OR grantee_project = %s)
             ORDER BY project, key
        """, (args.project, args.project, args.project, args.project))
        rows = cur.fetchall()
    if not rows:
        print("(no secrets)")
        return 0
    print(f"{'project':<25} {'key':<18} {'ver / grant':<28} updated_at")
    for project, key, info, ts in rows:
        print(f"{project:<25} {key:<18} {info:<28} {ts.isoformat()}")
    return 0


def cmd_get(args) -> int:
    vault = load_vault_yaml()
    with connect_meta(vault) as conn, conn.cursor() as cur:
        cur.execute("""
            SELECT ciphertext, key_version
              FROM vault.secrets
             WHERE project = %s AND key = %s
        """, (args.project, args.key))
        row = cur.fetchone()
    if row is None:
        sys.exit(f"not found: {args.project}.{args.key}")

    ciphertext, version = row
    keys = vault["master_key"]["keys"]
    b64 = keys.get(version) or keys.get(str(version))
    if b64 is None:
        sys.exit(f"key_version={version} missing in vault config")
    master_key = base64.b64decode(b64)

    aad = make_aad(args.project, args.key, version)
    value = decrypt(master_key, bytes(ciphertext), aad).decode("utf-8")
    print(value)
    return 0


def cmd_create_project(args) -> int:
    vault = load_vault_yaml()
    with connect_meta(vault, admin=True) as conn, conn.cursor() as cur:
        cur.execute("SELECT 1 FROM vault.projects WHERE project = %s", (args.project,))
        if cur.fetchone():
            print(f"project {args.project!r} already exists — skip")
            return 0

        cur.execute("""
            INSERT INTO vault.projects (project, db_name, is_active)
            VALUES (%s, %s, true)
        """, (args.project, args.db_name or args.project))
        cur.execute("""
            INSERT INTO vault.audit_log (project, action, actor, success)
            VALUES (%s, 'create_project', %s, true)
        """, (args.project, f"{os.getenv('USER', 'unknown')}:{os.uname().nodename}"))
        conn.commit()
    print(f"created project {args.project!r} (db: {args.db_name or args.project})")
    return 0


def cmd_grant(args) -> int:
    vault = load_vault_yaml()
    source_key = args.source_key or args.key
    actor = f"{os.getenv('USER', 'unknown')}:{os.uname().nodename}"

    with connect_meta(vault, admin=True) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT 1 FROM vault.secrets WHERE project = %s AND key = %s",
            (args.source_project, source_key),
        )
        if not cur.fetchone():
            sys.exit(f"source secret not found: {args.source_project}.{source_key}")

        cur.execute("""
            INSERT INTO vault.secret_grants
                (grantee_project, secret_key, source_project, source_key)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (grantee_project, secret_key) DO UPDATE
               SET source_project = EXCLUDED.source_project,
                   source_key     = EXCLUDED.source_key,
                   created_at     = now()
        """, (args.to_project, args.key, args.source_project, source_key))

        cur.execute("""
            INSERT INTO vault.audit_log
                (project, key, action, actor, success)
            VALUES (%s, %s, %s, %s, true)
        """, (args.to_project, args.key, f"grant:{args.source_project}.{source_key}", actor))
        conn.commit()

    clear_cache()
    print(f"granted {args.to_project}.{args.key} -> {args.source_project}.{source_key}")
    return 0


def cmd_protect_dpapi(args) -> int:
    if not VAULT_YAML.exists():
        sys.exit(f"plain file not found: {VAULT_YAML}")

    b64_plain = base64.b64encode(VAULT_YAML.read_bytes()).decode("ascii")
    ps_script = (
        "Add-Type -AssemblyName System.Security; "
        "$b64 = [Console]::In.ReadToEnd().Trim(); "
        "$raw = [Convert]::FromBase64String($b64); "
        "$enc = [System.Security.Cryptography.ProtectedData]::Protect("
        "$raw, $null, [System.Security.Cryptography.DataProtectionScope]::CurrentUser); "
        "[Console]::Out.Write([Convert]::ToBase64String($enc))"
    )
    res = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps_script],
        input=b64_plain,
        capture_output=True,
        text=True,
        check=True,
    )
    cipher_bytes = base64.b64decode(res.stdout.strip())

    fd = os.open(VAULT_YAML_DPAPI, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, cipher_bytes)
    finally:
        os.close(fd)
    os.chmod(VAULT_YAML_DPAPI, 0o600)

    # Проверяем, что расшифровка через Windows DPAPI / TPM работает, перед удалением оригинала
    clear_cache()
    test_cfg = load_vault_config()
    assert "master_key" in test_cfg, "DPAPI verification failed"

    VAULT_YAML.unlink()
    print(f"Vault protected via Windows DPAPI/TPM -> {VAULT_YAML_DPAPI} (plain vault.yaml removed)")
    return 0


# ---------- main ----------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="vault_cli")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_set = sub.add_parser("set")
    p_set.add_argument("--project", required=True)
    p_set.add_argument("--key", required=True)
    g = p_set.add_mutually_exclusive_group()
    g.add_argument("--value", default=None)
    g.add_argument("--generate", action="store_true")
    p_set.set_defaults(func=cmd_set)

    p_list = sub.add_parser("list")
    p_list.add_argument("--project", default=None)
    p_list.set_defaults(func=cmd_list)

    p_get = sub.add_parser("get")
    p_get.add_argument("--project", required=True)
    p_get.add_argument("--key", required=True)
    p_get.set_defaults(func=cmd_get)

    p_create = sub.add_parser("create-project")
    p_create.add_argument("--project", required=True)
    p_create.add_argument("--db-name", default=None, help="имя БД (по умолчанию = project)")
    p_create.set_defaults(func=cmd_create_project)

    p_grant = sub.add_parser("grant")
    p_grant.add_argument("--to", dest="to_project", required=True, help="кому выдать доступ")
    p_grant.add_argument("--from", dest="source_project", required=True, help="откуда взять секрет")
    p_grant.add_argument("--key", required=True, help="имя ключа у получателя")
    p_grant.add_argument("--source-key", default=None, help="имя ключа в источнике (если отличается)")
    p_grant.set_defaults(func=cmd_grant)

    p_dpapi = sub.add_parser("protect-dpapi")
    p_dpapi.set_defaults(func=cmd_protect_dpapi)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
