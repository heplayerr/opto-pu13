"""Пакетная обработка до 20 видеозаписей циклов с полной изоляцией сбоев по отдельным файлам."""
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import uuid

from ..database import get_conn, init_db
from .cycle_runner import CycleRunner


def run_batch_processing(
    files: list[tuple[str, str]],  # [(display_name, file_path), ...]
    program_id: str,
    panel_config_id: str | None = None,
    operator_id: str = "engineer_01",
    shift_name: str = "Смена 1",
    runner: CycleRunner | None = None,
) -> dict[str, Any]:
    init_db()
    if len(files) > 20:
        files = files[:20]

    batch_id = f"BATCH-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4].upper()}"
    created_at = datetime.now(timezone.utc).isoformat()
    cycle_runner = runner or CycleRunner()

    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO batch_jobs (batch_id, created_at, operator_id, program_id, panel_config_id, total_files, status)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (batch_id, created_at, operator_id, program_id, panel_config_id or "pu13_default", len(files), "running"),
        )

    completed = 0
    failed = 0
    items_out: list[dict[str, Any]] = []

    for filename, fpath in files:
        try:
            p = Path(fpath)
            source_type = "png_sequence" if p.is_dir() else "video"
            res = cycle_runner.run_cycle(
                source_type=source_type,
                source_target=str(p),
                program_id=program_id,
                panel_config_id=panel_config_id,
                operator_id=operator_id,
                shift_name=shift_name,
                frame_step=3,
            )
            item = {
                "filename": filename,
                "status": "completed",
                "cycle_code": res["cycle_code"],
                "overall_verdict": res["overall_verdict"],
                "error_message": None,
            }
            completed += 1
        except Exception as exc:
            # Сбой одной записи НЕ останавливает обработку остальных
            item = {
                "filename": filename,
                "status": "failed",
                "cycle_code": None,
                "overall_verdict": "ошибка чтения файла",
                "error_message": str(exc),
            }
            failed += 1

        items_out.append(item)
        with get_conn() as conn:
            conn.execute(
                """
                INSERT INTO batch_items (batch_id, filename, status, cycle_code, overall_verdict, error_message)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    batch_id,
                    item["filename"],
                    item["status"],
                    item["cycle_code"],
                    item["overall_verdict"],
                    item["error_message"],
                ),
            )
            conn.execute(
                "UPDATE batch_jobs SET completed_files = ?, failed_files = ? WHERE batch_id = ?",
                (completed, failed, batch_id),
            )

    final_status = "completed" if failed == 0 else ("completed_with_errors" if completed > 0 else "failed")
    with get_conn() as conn:
        conn.execute("UPDATE batch_jobs SET status = ? WHERE batch_id = ?", (final_status, batch_id))

    return {
        "batch_id": batch_id,
        "created_at": created_at,
        "program_id": program_id,
        "total_files": len(files),
        "completed_files": completed,
        "failed_files": failed,
        "status": final_status,
        "items": items_out,
    }


def list_batches(limit: int = 30) -> list[dict[str, Any]]:
    init_db()
    with get_conn() as conn:
        jobs = [dict(r) for r in conn.execute("SELECT * FROM batch_jobs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()]
        for job in jobs:
            job["items"] = [
                dict(ir)
                for ir in conn.execute("SELECT * FROM batch_items WHERE batch_id = ? ORDER BY id ASC", (job["batch_id"],)).fetchall()
            ]
        return jobs
