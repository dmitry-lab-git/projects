import logging
from datetime import datetime, timedelta
from pathlib import Path

try:
    from doc_ingress_hub.config import ARCHIVE_STORAGE, RETENTION_DAYS
except ModuleNotFoundError:
    from config import ARCHIVE_STORAGE, RETENTION_DAYS


def _fetch_verified_uuids(conn, candidate_uuids: list[str]) -> set[str]:
    """Пакетно проверяет, для каких UUID в БД сохранен непустой BLOB и завершена обработка."""
    if not candidate_uuids:
        return set()

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT b.source_file_id::text
            FROM processing.source_file_blobs b
            JOIN file_storage.source_files f ON f.id = b.source_file_id
            WHERE b.source_file_id::text = ANY(%s)
              AND octet_length(b.compressed_data) > 0
              AND COALESCE(f.is_important, false) = false
              AND f.doc_type != 'PENDING'
            """,
            (candidate_uuids,),
        )
        return {row[0] for row in cur.fetchall() if row[0]}


def run_buffer_cleanup(conn) -> int:
    """
    Процесс 4: Очистка локального буфера старше RETENTION_DAYS (90 дней)
    после подтверждения наличия непустого BLOB в PostgreSQL.
    """
    if not ARCHIVE_STORAGE.exists():
        return 0

    cutoff_date = datetime.now() - timedelta(days=RETENTION_DAYS)
    deleted_files = 0

    for date_dir in ARCHIVE_STORAGE.iterdir():
        if not date_dir.is_dir():
            continue

        try:
            dir_date = datetime.strptime(date_dir.name, "%Y-%m-%d")
        except ValueError:
            continue

        if dir_date >= cutoff_date:
            continue

        # Собираем все файлы в папке за дату и их UUID из префикса имени <uuid>_<original_name>
        dir_files: list[tuple[Path, str]] = []
        for file_path in date_dir.iterdir():
            if not file_path.is_file():
                continue
            possible_uuid = file_path.name.split("_", 1)[0]
            dir_files.append((file_path, possible_uuid))

        if not dir_files:
            try:
                date_dir.rmdir()
            except OSError:
                pass
            continue

        # Проверяем всю папку одним запросом к БД
        candidate_uuids = list({uid for _, uid in dir_files})
        verified_uuids = _fetch_verified_uuids(conn, candidate_uuids)

        for file_path, possible_uuid in dir_files:
            if possible_uuid in verified_uuids:
                try:
                    file_path.unlink()
                    deleted_files += 1
                except OSError as exc:
                    logging.error(f"[Janitor] Ошибка при удалении файла {file_path}: {exc}")
            else:
                logging.warning(f"[Janitor] Пропущен файл без подтвержденного BLOB в БД: {file_path}")

        # Удаляем папку даты, если она полностью опустела
        try:
            if not any(date_dir.iterdir()):
                date_dir.rmdir()
        except OSError:
            pass

    if deleted_files:
        logging.info(f"[Janitor] Очищено {deleted_files} файлов старше {RETENTION_DAYS} дней.")
    return deleted_files
