import json
import logging
import shutil
from pathlib import Path
from api_manager.service import secure_api_call
from core.db_utils.db_access import get_status_id

try:
    from doc_ingress_hub.config import (
        ALLOWED_DOMAINS,
        INGRESS_STORAGE,
        PROMPT_PATH,
        TRIAGE_MODEL,
        UNSORTED_DIR_NAME,
        get_ledger_conn,
    )
except ModuleNotFoundError:
    from config import (
        ALLOWED_DOMAINS,
        INGRESS_STORAGE,
        PROMPT_PATH,
        TRIAGE_MODEL,
        UNSORTED_DIR_NAME,
        get_ledger_conn,
    )

MAX_TRIAGE_BATCH = 100  # Предохранитель от бесконечной выборки за один запуск


def _parse_triage_json(raw_text: str) -> dict | None:
    if not raw_text:
        return None
    clean = raw_text.strip()
    if clean.startswith("```"):
        parts = clean.split("```")
        clean = parts[1] if len(parts) > 1 else parts[0]
        if clean.startswith("json"):
            clean = clean[4:]
    try:
        return json.loads(clean.strip())
    except Exception as e:
        logging.error(f"[Classifier] Ошибка парсинга JSON: {e}. Сырой ответ: {raw_text[:100]}...")
        return None


def _normalize_domain(raw_domain: str | None) -> str | None:
    if not raw_domain:
        return None
    normalized = str(raw_domain).strip().lower()
    if normalized in ALLOWED_DOMAINS:
        return normalized
    return None


def _move_file_to_folder(src_path: Path, folder_name: str) -> Path:
    target_dir = INGRESS_STORAGE / folder_name
    target_dir.mkdir(parents=True, exist_ok=True)
    dest_path = target_dir / src_path.name

    if dest_path.exists() and dest_path != src_path:
        stem, suffix = src_path.stem, src_path.suffix
        counter = 1
        while dest_path.exists():
            dest_path = target_dir / f"{stem}_{counter}{suffix}"
            counter += 1

    if src_path != dest_path:
        shutil.move(str(src_path), str(dest_path))
    return dest_path


def _call_api_via_ledger(ledger_conn, client, prompt_text: str, uid_str: str, file_path: str):
    return secure_api_call(
        client=client,
        prompt_text=prompt_text,
        conn=ledger_conn,
        source_uuid=uid_str,
        model_name=TRIAGE_MODEL,
        target_name="doc_triage",
        file_path=file_path,
    )


def run_ai_triage(conn, client, ledger_conn=None) -> int:
    """Процесс 2: AI-классификация документов из household.file_storage.source_files и раскладка по доменам."""
    prompt_text = PROMPT_PATH.read_text(encoding="utf-8")
    classified_count = 0
    seen_ids = set()

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, file_path, file_name
            FROM file_storage.source_files
            WHERE doc_type = 'PENDING'
            ORDER BY created_at ASC
            LIMIT %s
            """,
            (MAX_TRIAGE_BATCH,),
        )
        pending_rows = cur.fetchall()

    if not pending_rows:
        logging.info("[Classifier] Нет новых файлов для AI-классификации.")
        return 0

    status_ready_id = get_status_id(conn, "source_files", "READY_TO_SEND")
    status_unknown_id = get_status_id(conn, "source_files", "UNKNOWN")
    status_classified_id = get_status_id(conn, "source_files", "CLASSIFIED")
    status_deleted_id = get_status_id(conn, "source_files", "DELETED")
    status_error_id = get_status_id(conn, "source_files", "API_ERROR")

    for file_uuid, file_path, file_name in pending_rows:
        uid_str = str(file_uuid)
        if uid_str in seen_ids:
            logging.critical(f"[Classifier] Повторный ID в выборке: {uid_str}. Прерываем цикл.")
            break
        seen_ids.add(uid_str)

        current_path = Path(file_path) if file_path else None
        if not current_path or not current_path.exists():
            logging.warning(f"[Classifier] Файл {file_name} отсутствует на диске. Статус -> DELETED.")
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE file_storage.source_files
                    SET doc_type = 'UNKNOWN',
                        status_id = %s,
                        reject_reason = 'Missing file on disk during triage'
                    WHERE id = %s
                    """,
                    (status_deleted_id, file_uuid),
                )
            conn.commit()
            continue

        logging.info(f"[Classifier] Классификация файла: {file_name} ({uid_str})")
        moved_path: Path | None = None
        try:
            if ledger_conn is not None:
                response = _call_api_via_ledger(ledger_conn, client, prompt_text, uid_str, str(current_path))
            else:
                with get_ledger_conn() as managed_ledger_conn:
                    response = _call_api_via_ledger(managed_ledger_conn, client, prompt_text, uid_str, str(current_path))

            if not response:
                raise RuntimeError("Пустой ответ от secure_api_call")

            data = _parse_triage_json(response) or {}
            doc_type = str(data.get("doc_type", "UNKNOWN")).upper().strip()
            doc_title = data.get("doc_title") or "UNKNOWN"
            domain = _normalize_domain(data.get("domain"))

            if doc_type == "RECEIPT":
                target_status_id = status_ready_id
            elif domain is None or doc_type == "UNKNOWN":
                target_status_id = status_unknown_id
            else:
                target_status_id = status_classified_id

            final_path = current_path
            if doc_type != "RECEIPT":
                target_folder = domain if domain is not None else UNSORTED_DIR_NAME
                final_path = _move_file_to_folder(current_path, target_folder)
                if final_path != current_path:
                    moved_path = final_path

            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE file_storage.source_files
                    SET doc_type = %s,
                        doc_title = %s,
                        file_path = %s,
                        status_id = %s
                    WHERE id = %s
                    """,
                    (doc_type, doc_title, str(final_path), target_status_id, file_uuid),
                )

            conn.commit()
            classified_count += 1
            logging.info(
                f"[Classifier] Готово: {file_name} -> domain={domain or UNSORTED_DIR_NAME}, "
                f"type={doc_type}, title='{doc_title}'"
            )

        except Exception as e:
            conn.rollback()
            if moved_path and moved_path.exists() and current_path and not current_path.exists():
                try:
                    shutil.move(str(moved_path), str(current_path))
                except Exception as rollback_err:
                    logging.error(f"[Classifier] Не удалось вернуть файл {moved_path} назад: {rollback_err}")

            logging.error(f"[Classifier] Сбой на файле {uid_str}: {e}. Переводим в API_ERROR.")
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE file_storage.source_files
                    SET status_id = %s, reject_reason = %s
                    WHERE id = %s
                    """,
                    (status_error_id, f"Triage error: {str(e)[:200]}", file_uuid),
                )
            conn.commit()

    return classified_count