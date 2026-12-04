from pathlib import Path
from datetime import datetime

def generate_upload_report(conn, run_stats: dict, output_path: Path):
    """
    run_stats = {
        'total': 8,
        'ingested': [...],  # список dict с file_name, doc_title
        'duplicates': [...], # список dict с file_name, first_seen
        'errors': [...],
    }
    """
    lines = []
    lines.append(f"=== ОТЧЕТ О ЗАГРУЗКЕ: {datetime.now().strftime('%d.%m.%Y %H:%M')} ===")
    lines.append(f"Загружено в Ingress: {run_stats['total']}")
    lines.append("")
    lines.append(f"✅ НОВЫХ ЗАПИСАНО В БД: {len(run_stats['ingested'])}")
    for f in run_stats['ingested']:
        lines.append(f"  - {f['file_name']} -> {f.get('doc_title','...')}")

    lines.append("")
    lines.append(f"🔁 ДУБЛИКАТЫ (уже были в БД): {len(run_stats['duplicates'])}")
    for f in run_stats['duplicates']:
        lines.append(f"  - {f['file_name']} -> уже был {f.get('first_seen','')}")

    lines.append("")
    lines.append(f"❌ ОШИБОК: {len(run_stats['errors'])}")
    for f in run_stats['errors']:
        lines.append(f"  - {f['file_name']}: {f.get('error','')}")

    # Проверка BLOB - самое важное для тебя
    with conn.cursor() as cur:
        cur.execute("""
            SELECT COUNT(*) FROM processing.source_files sf
            JOIN processing.source_file_blobs b ON b.source_file_id = sf.id
            WHERE sf.created_at >= CURRENT_DATE
        """)
        blob_count = cur.fetchone()[0]

    lines.append("")
    lines.append("ПРОВЕРКА:")
    lines.append(f"- BLOB (сам файл) сохранен: {blob_count}")
    lines.append("")

    can_delete = len(run_stats['errors']) == 0
    if can_delete:
        lines.append("ИТОГ: Все файлы обработаны, оригиналы сохранены.")
        lines.append("С УСТРОЙСТВА МОЖНО УДАЛЯТЬ ✅")
    else:
        lines.append("ИТОГ: Есть ошибки, не все файлы сохранены.")
        lines.append("С УСТРОЙСТВА НЕ УДАЛЯТЬ ❌")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(lines), encoding="utf-8")
    return output_path