"""
Загрузчик секретов из vault.secrets и vault.secret_grants для использования в config.py.
Поддерживает аппаратную защиту мастер-конфига через Windows DPAPI / TPM (vault.yaml.dpapi).
"""

from __future__ import annotations

import base64
from pathlib import Path
import subprocess

import psycopg
import yaml

from .vault_crypto import decrypt, make_aad

VAULT_DIR = Path.home() / "Projects/secure_folder"
VAULT_YAML = VAULT_DIR / "vault.yaml"
VAULT_YAML_DPAPI = VAULT_DIR / "vault.yaml.dpapi"

# Кэш в оперативной памяти процесса
_SECRETS_CACHE: dict[str, dict[str, str]] = {}
_YAML_CACHE: dict | None = None


def unprotect_dpapi_file(dpapi_path: Path) -> str:
    """Расшифровывает файл через Windows DPAPI (CurrentUser / TPM) без записи на диск."""
    b64_cipher = base64.b64encode(dpapi_path.read_bytes()).decode("ascii")
    ps_script = (
        "Add-Type -AssemblyName System.Security; "
        "$b64 = [Console]::In.ReadToEnd().Trim(); "
        "$enc = [Convert]::FromBase64String($b64); "
        "$dec = [System.Security.Cryptography.ProtectedData]::Unprotect("
        "$enc, $null, [System.Security.Cryptography.DataProtectionScope]::CurrentUser); "
        "[Console]::Out.Write([Text.Encoding]::UTF8.GetString($dec))"
    )
    res = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps_script],
        input=b64_cipher,
        capture_output=True,
        text=True,
        check=True,
    )
    return res.stdout


def load_vault_config() -> dict:
    """Загружает расшифрованный конфиг Vault (из DPAPI или plain vault.yaml)."""
    global _YAML_CACHE
    if _YAML_CACHE is not None:
        return _YAML_CACHE

    if VAULT_YAML_DPAPI.exists():
        raw_yaml = unprotect_dpapi_file(VAULT_YAML_DPAPI)
        _YAML_CACHE = yaml.safe_load(raw_yaml)
        return _YAML_CACHE

    if VAULT_YAML.exists():
        _YAML_CACHE = yaml.safe_load(VAULT_YAML.read_text(encoding="utf-8"))
        return _YAML_CACHE

    return {}


def _decrypt_row(
    keys: dict,
    aad_project: str,
    aad_key: str,
    ciphertext: bytes,
    version: int,
) -> str | None:
    b64 = keys.get(version) or keys.get(str(version))
    if not b64:
        return None
    master_key = base64.b64decode(b64)
    aad = make_aad(aad_project, aad_key, version)
    try:
        return decrypt(master_key, bytes(ciphertext), aad).decode("utf-8")
    except Exception:
        return None


def get_secrets_for_project(project: str) -> dict[str, str]:
    """
    Возвращает словарь {KEY: VALUE} с расшифрованными секретами для проекта,
    включая секреты, выданные через vault.secret_grants.
    """
    if project in _SECRETS_CACHE:
        return _SECRETS_CACHE[project]

    vault = load_vault_config()
    if not vault:
        return {}

    m = vault["meta_db"]

    try:
        with psycopg.connect(
            host=m["host"], port=m["port"], dbname=m["dbname"],
            user=m["user"], password=m["password"]
        ) as conn, conn.cursor() as cur:
            # 1. Собственные секреты проекта
            cur.execute(
                "SELECT key, ciphertext, key_version FROM vault.secrets WHERE project = %s",
                (project,),
            )
            own_rows = cur.fetchall()

            # 2. Выданные доступы (grants) из других сущностей
            cur.execute(
                """
                SELECT g.secret_key, s.project, s.key, s.ciphertext, s.key_version
                  FROM vault.secret_grants g
                  JOIN vault.secrets s
                    ON s.project = g.source_project AND s.key = g.source_key
                 WHERE g.grantee_project = %s
                """,
                (project,),
            )
            grant_rows = cur.fetchall()
    except Exception:
        return {}

    if not own_rows and not grant_rows:
        return {}

    keys = vault["master_key"]["keys"]
    secrets_dict: dict[str, str] = {}

    # Сначала заполняем grants, затем собственные секреты (локальные имеют приоритет)
    for target_key, src_proj, src_key, ciphertext, version in grant_rows:
        val = _decrypt_row(keys, src_proj, src_key, ciphertext, version)
        if val is not None:
            secrets_dict[target_key] = val

    for k, ciphertext, version in own_rows:
        val = _decrypt_row(keys, project, k, ciphertext, version)
        if val is not None:
            secrets_dict[k] = val

    _SECRETS_CACHE[project] = secrets_dict
    return secrets_dict


def clear_cache() -> None:
    global _YAML_CACHE
    _SECRETS_CACHE.clear()
    _YAML_CACHE = None
