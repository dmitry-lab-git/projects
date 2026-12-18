"""Дисковая память без потерь с автоиндексацией (INDEX.md) и WSL-поиском."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
MEM_DIR = BASE_DIR / ".cto_agent" / "memory"
NOTES_DIR = MEM_DIR / "notes"
ARCHIVE_PATH = MEM_DIR / "archive.jsonl"
INDEX_PATH = MEM_DIR / "INDEX.md"
DOCS_DIR = BASE_DIR / "docs"

def ensure_memory_dirs() -> None:
    NOTES_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_DIR.mkdir(parents=True, exist_ok=True)

def archive_overflow(history: list, keep_last: int = 6) -> list:
    """Оставляет в RAM последние keep_last сообщений, а старые пишет в archive.jsonl."""
    ensure_memory_dirs()
    if len(history) <= keep_last:
        return list(history)

    overflow = history[:-keep_last]
    kept = list(history[-keep_last:])
    ts = datetime.now(timezone.utc).isoformat()

    with ARCHIVE_PATH.open("a", encoding="utf-8") as f:
        for msg in overflow:
            rec = {"ts": ts, **msg}
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return kept

def _extract_meta(path: Path) -> tuple[str, str]:
    """Извлекает заголовок (# ...) и первую содержательную строку файла."""
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except Exception:
        return path.name, ""

    title = path.name
    summary = ""
    for line in lines:
        s = line.strip()
        if not s:
            continue
        if s.startswith("#") and title == path.name:
            title = s.lstrip("#").strip()
            continue
        if not s.startswith(("|", "---", "```")):
            summary = re.sub(r"\s+", " ", s)[:120]
            break
    return title, summary

def rebuild_index(max_entries: int = 80) -> str:
    """Пересобирает INDEX.md по всем заметкам в notes/ и документации в docs/."""
    ensure_memory_dirs()
    files: list[Path] = []
    for folder in (DOCS_DIR, NOTES_DIR):
        if folder.is_dir():
            files.extend(sorted(folder.rglob("*.md")))

    progress_block = []
    prog_file = NOTES_DIR / "PROGRESS.md"
    if prog_file.is_file():
        prog_lines = prog_file.read_text(encoding="utf-8", errors="replace").splitlines()[:25]
        progress_block = ["## Текущий прогресс (PROGRESS.md)", *prog_lines, ""]

    lines = [
        "# Индекс долговременной памяти и документации (INDEX)",
        "Для поиска по содержимому используй run_shell: `rg -n -i \"<слово>\" .cto_agent/memory docs`",
        "",
        *progress_block,
    ]
    if not files:
        lines.append("- Заметок пока нет. Сохраняй ключевые выводы в `.cto_agent/memory/notes/<topic>.md`.")
    else:
        for f in files[:max_entries]:
            rel = f.relative_to(BASE_DIR).as_posix()
            title, summary = _extract_meta(f)
            lines.append(f"- `{rel}` — **{title}**: {summary}")

    if ARCHIVE_PATH.is_file():
        lines.append(f"\nАрхив вытесненных ходов: `.cto_agent/memory/archive.jsonl` (поиск через `rg -i`).")

    content = "\n".join(lines) + "\n"
    INDEX_PATH.write_text(content, encoding="utf-8")
    return content
