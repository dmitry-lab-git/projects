from __future__ import annotations

import hashlib
import logging
import mimetypes
import os
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

try:
    from core.db_utils.db_access import get_status_id as db_get_status_id
except ImportError:
    db_get_status_id = None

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
EXCLUDED_DIRS = {"receipts_income"}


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

    if "important" in rel_parts:
        return "root_unsorted/Important", True
    return "root_unsorted", False


def _resolve_status_id(conn, status_code: str) -> str:
    """Возвращает UUID статуса через общую утилиту или прямой запрос."""
    if db_get_status_id is not None:
        return str(db_get_status_id(conn, "source_files", status_code))

    with conn.cursor() as cur:
        cur.execute(
            "SELECT id::text FROM dicts.dict_statuses WHERE code = %s LIMIT 1",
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


def _collect_ingress_files(resolved_root: Path) -> list[Path]:
    """Рекурсивно собирает файлы, исключая папку чеков receipts_income на уровне обхода."""
    collected: list[Path] = []
    for root, dirs, filenames in os.walk(resolved_root):
        # Исключаем папку чеков и скрытые системные папки из дальнейшего обхода
        dirs[:] = [
            d for d in dirs
            if d.lower() not in EXCLUDED_DIRS and not d.startswith(".")
        ]
        root_path = Path(root)
        for name in filenames:
            if name.startswith(".") or name.startswith("~$") or name in IGNORED_NAMES:
                continue
            collected.append(root_path / name)
    return collected


def run_ingestion() -> dict[str, int]:
    """
    Сканирует Ingress (исключая receipts_income), индексирует метаданные
    в file_storage.source_files и атомарно переносит файлы в ARCHIVE_STORAGE.
    """
    stats = {"scanned": 0, "ingested": 0, "duplicates": 0, "errors": 0}
    resolved_root = INGRESS_ROOT.resolve()

    if not resolved_root.exists():
        logger.warning("[Ingestor] Директория Ingress не найдена: %s", resolved_root)
        return stats

    ensure_storage_dirs()
    files = _collect_ingress_files(resolved_root)

    if not files:
        logger.info("[Ingestor] Папка Ingress пуста. Новых файлов нет.")
        return stats

    # Предварительное чтение метаданных и хэшей до открытия транзакций БД
    prepared_items = []
    hashes_to_check: set[str] = set()

    for file_path in files:
        stats["scanned"] += 1
        zone, is_important = detect_ingress_zone(file_path, resolved_root)
        mime_type = detect_mime_type(file_path)

        try:
            stat = file_path.stat()
            file_hash = calculate_sha256(file_path)
            orig_size = stat.st_size
            is_readable = True
            reject_reason = None
            hashes_to_check.add(file_hash)
        except OSError as exc:
            logger.warning("[Ingestor] Не удалось прочитать файл %s: %s", file_path, exc)
            file_hash = None
            orig_size = None
            is_readable = False
            reject_reason = str(exc)

        prepared_items.append({
            "path": file_path,
            "zone": zone,
            "is_important": is_important,
            "mime_type": mime_type,
            "hash": file_hash,
            "size": orig_size,
            "is_readable": is_readable,
            "reject_reason": reject_reason,
        })

    with get_household_conn() as conn:
        ingested_status_id = _resolve_status_id(conn, "INGESTED")
        unreadable_status_id = _resolve_status_id(conn, "UNREADABLE")

        # Пакетная проверка существующих хэшей одним запросом к БД
        existing_hashes: set[str] = set()
        if hashes_to_check:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT file_hash FROM file_storage.source_files WHERE file_hash = ANY(%s)",
                    (list(hashes_to_check),),
                )
                existing_hashes = {row[0] for row in cur.fetchall() if row[0]}

        for item in prepared_items:
            file_path: Path = item["path"]
            file_hash: str | None = item["hash"]
            is_important: bool = item["is_important"]
            zone: str = item["zone"]
            now_naive = datetime.now(timezone.utc).replace(tzinfo=None)

            # Проверка на дубликат (в БД или внутри текущей пачки)
            if file_hash and file_hash in existing_hashes:
                stats["duplicates"] += 1
                if is_important:
                    logger.info("[Ingestor] Дубликат [IMPORTANT] оставлен на месте: %s", file_path.name)
                else:
                    try:
                        file_path.unlink(missing_ok=True)
                        logger.info("[Ingestor] Дубликат удалён из входа: %s", file_path.name)
                    except OSError as unlink_err:
                        logger.warning("[Ingestor] Не удалось удалить дубликат %s: %s", file_path.name, unlink_err)
                continue

            file_uuid = str(uuid.uuid4())
            status_id = ingested_status_id if item["is_readable"] else unreadable_status_id

            if is_important:
                final_path = str(file_path.resolve())
                move_target: Path | None = None
            else:
                dest_dir = ARCHIVE_STORAGE / now_naive.strftime("%Y-%m-%d")
                dest_dir.mkdir(parents=True, exist_ok=True)
                move_target = dest_dir / f"{file_uuid}_{file_path.name}"
                final_path = str(move_target)

            moved = False
            try:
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
                            item["size"],
                            item["mime_type"],
                            now_naive.date(),
                            now_naive,
                            status_id,
                            file_hash,
                            item["reject_reason"],
                            zone,
                            is_important,
                            file_path.name[:255],
                        ),
                    )

                # Перемещаем файл ДО commit, чтобы при ошибке ФС откатить транзакцию БД
                if move_target is not None:
                    shutil.move(str(file_path), str(move_target))
                    moved = True

                conn.commit()

                if file_hash:
                    existing_hashes.add(file_hash)

                if moved:
                    logger.info("[Ingestor] Принят (%s): %s -> %s", zone, file_path.name, move_target)
                else:
                    logger.info("[Ingestor] Принят [IMPORTANT]: %s (оставлен в Important)", file_path.name)

                stats["ingested"] += 1

            except Exception as exc:
                conn.rollback()
                # Если файл успели перенести, а commit в БД упал — возвращаем файл на место
                if moved and move_target is not None and move_target.exists() and not file_path.exists():
                    try:
                        shutil.move(str(move_target), str(file_path))
                    except Exception as rb_err:
                        logger.critical("[Ingestor] Ошибка отката файла %s: %s", move_target, rb_err)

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


