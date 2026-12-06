from __future__ import annotations

import hashlib
import logging
import mimetypes
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

try:
    from doc_ingress_hub.config import (
        ARCHIVE_STORAGE,
        INGRESS_ROOT,
        INGRESS_STORAGE,
        UNSORTED_DIR_NAME,
        get_household_conn,
    )
except ModuleNotFoundError:
    from config import (
        ARCHIVE_STORAGE,
        INGRESS_ROOT,
        INGRESS_STORAGE,
        UNSORTED_DIR_NAME,
        get_household_conn,
    )

logger = logging.getLogger(__name__)

IGNORED_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini"}


def calculate_sha256(file_path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Вычисляет SHA-256 хэш файла потоково."""
    sha256 = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(chunk_size), b""):
            sha256.update(chunk)
    return sha256.hexdigest()


def detect_mime_type(file_path: Path) -> str | None:
    """Определяет MIME-тип файла по имени/расширению."""
    mime, _ = mimetypes.guess_type(file_path.name)
    if mime:
        return mime[:100]
    fallback = {
        ".heic": "image/heic",
        ".heif": "image/heif",
        ".pdf": "application/pdf",
    }
    return fallback.get(file_path.suffix.lower())


def detect_ingress_zone(file_path: Path, ingress_root: Path = INGRESS_ROOT) -> tuple[str, bool]:
    """
    Определяет зону входа и флаг неприкосновенности Important по пути файла.
    Возвращает: (ingress_zone, is_important)
    """
    resolved_file = file_path.resolve()
    resolved_root = ingress_root.resolve()
    rel_parts = [p.lower() for p in resolved_file.relative_to(resolved_root).parts]

    if "important" in rel_parts and "receipts_income" in rel_parts:
        return "receipts_income/Important", True
    if "receipts_income" in rel_parts:
        return "receipts_income", False
    return "root_unsorted", False


def get_status_id(conn, status_code: str) -> str:
    """Возвращает UUID статуса по коду из dicts.dict_statuses."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id::text
              FROM dicts.dict_statuses
             WHERE code = %s
             LIMIT 1
            """,
            (status_code,),
        )
        row = cur.fetchone()
    if not row:
        raise RuntimeError(f"Статус '{status_code}' не найден в dicts.dict_statuses")
    return row[0]


def ensure_storage_dirs() -> None:
    """Создаёт базовые каталоги архива и отсортированного хранилища."""
    ARCHIVE_STORAGE.mkdir(parents=True, exist_ok=True)
    INGRESS_STORAGE.mkdir(parents=True, exist_ok=True)
    (INGRESS_STORAGE / UNSORTED_DIR_NAME).mkdir(parents=True, exist_ok=True)


def run_ingestion() -> dict[str, int]:
    """
    Сканирует Ingress (кроме зоны чеков receipts_income), индексирует метаданные файлов
    в file_storage.source_files (household) и переносит обычные файлы в ARCHIVE_STORAGE после commit.
    """
    stats = {"scanned": 0, "ingested": 0, "duplicates": 0, "errors": 0, "skipped_receipts": 0}
    resolved_root = INGRESS_ROOT.resolve()

    if not resolved_root.exists():
        logger.warning("[Ingestor] Директория Ingress не найдена: %s", resolved_root)
        return stats

    ensure_storage_dirs()

    files = [
        f
        for f in resolved_root.rglob("*")
        if f.is_file()
        and not f.name.startswith(".")
        and not f.name.startswith("~$")
        and f.name not in IGNORED_NAMES
    ]

    if not files:
        logger.info("[Ingestor] Папка Ingress пуста. Новых файлов нет.")
        return stats

    with get_household_conn() as conn:
        ingested_status_id = get_status_id(conn, "INGESTED")
        unreadable_status_id = get_status_id(conn, "UNREADABLE")

        for file_path in files:
            zone, is_important = detect_ingress_zone(file_path, resolved_root)
            if zone.startswith("receipts_income"):
                stats["skipped_receipts"] += 1
                logger.info(
                    "[Ingestor] Пропуск зоны чеков (%s): %s — передаётся в receipts_processor",
                    zone,
                    file_path.name,
                )
                continue

            stats["scanned"] += 1
            now_naive = datetime.now(timezone.utc).replace(tzinfo=None)
            mime_type = detect_mime_type(file_path)

            try:
                stat = file_path.stat()
                file_hash = calculate_sha256(file_path)
                orig_size = stat.st_size
                status_id = ingested_status_id
                reject_reason = None
            except OSError as exc:
                logger.warning("[Ingestor] Не удалось прочитать файл %s: %s", file_path, exc)
                file_hash = None
                orig_size = None
                status_id = unreadable_status_id
                reject_reason = str(exc)

            try:
                with conn.cursor() as cur:
                    if file_hash:
                        cur.execute(
                            "SELECT id FROM file_storage.source_files WHERE file_hash = %s",
                            (file_hash,),
                        )
                        if cur.fetchone():
                            stats["duplicates"] += 1
                            if is_important:
                                logger.info(
                                    "[Ingestor] Дубликат [IMPORTANT] оставлен на месте: %s",
                                    file_path.name,
                                )
                            else:
                                file_path.unlink()
                                logger.info(
                                    "[Ingestor] Дубликат удалён из входа: %s",
                                    file_path.name,
                                )
                            conn.commit()
                            continue

                file_uuid = str(uuid.uuid4())
                if is_important:
                    final_path = str(file_path.resolve())
                    move_target: Path | None = None
                else:
                    dest_dir = ARCHIVE_STORAGE / now_naive.strftime("%Y-%m-%d")
                    dest_dir.mkdir(parents=True, exist_ok=True)
                    move_target = dest_dir / f"{file_uuid}_{file_path.name}"
                    final_path = str(move_target)

                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO file_storage.source_files (
                            id, file_name, file_path, file_size, mime_type,
                            upload_date, created_at, status_id, file_hash,
                            reject_reason, ingress_zone, is_important,
                            doc_type, doc_title
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'PENDING', %s)
                        """,
                        (
                            file_uuid,
                            file_path.name[:512],
                            final_path,
                            orig_size,
                            mime_type,
                            now_naive.date(),
                            now_naive,
                            status_id,
                            file_hash,
                            reject_reason,
                            zone,
                            is_important,
                            file_path.name[:255],
                        ),
                    )

                conn.commit()

                if move_target is not None:
                    shutil.move(str(file_path), str(move_target))
                    logger.info(
                        "[Ingestor] Принят (%s): %s -> %s",
                        zone,
                        file_path.name,
                        move_target,
                    )
                else:
                    logger.info(
                        "[Ingestor] Принят [IMPORTANT]: %s (оставлен в Important)",
                        file_path.name,
                    )

                stats["ingested"] += 1

            except Exception as exc:
                conn.rollback()
                stats["errors"] += 1
                logger.error("[Ingestor] Ошибка при индексации %s: %s", file_path.name, exc)

    return stats


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )
    result = run_ingestion()
    logger.info("[Ingestor] Итог: %s", result)