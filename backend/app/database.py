"""Слой хранения данных в SQLite: циклы испытаний, шаги, кадры-доказательства, аномалии и пакетные задачи."""
from pathlib import Path
import json
import sqlite3
from typing import Any

from .config_loader import DATA_DIR

DB_PATH = DATA_DIR / "pu13_vision.db"


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS cycles (
                cycle_code TEXT PRIMARY KEY,
                program_id TEXT NOT NULL,
                program_name TEXT NOT NULL,
                panel_config_id TEXT NOT NULL,
                source_type TEXT NOT NULL,
                source_target TEXT NOT NULL,
                operator_id TEXT NOT NULL,
                shift_name TEXT NOT NULL,
                algorithm_version TEXT NOT NULL,
                started_at TEXT NOT NULL,
                finished_at TEXT,
                status TEXT NOT NULL,
                overall_verdict TEXT NOT NULL,
                gyro_started_ms INTEGER,
                gyro_finished_ms INTEGER,
                gyro_status TEXT,
                frames_processed INTEGER DEFAULT 0,
                avg_frame_ms REAL DEFAULT 0.0,
                avg_confidence REAL DEFAULT 0.0,
                closed_automatically INTEGER DEFAULT 1,
                azimuth_deg REAL,
                summary_json TEXT,
                program_snapshot_json TEXT,
                panel_snapshot_json TEXT
            );

            CREATE TABLE IF NOT EXISTS cycle_steps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                cycle_code TEXT NOT NULL,
                step_id INTEGER NOT NULL,
                step_name TEXT NOT NULL,
                command_sent TEXT,
                started_ms INTEGER,
                finished_ms INTEGER,
                duration_ms INTEGER,
                verdict TEXT NOT NULL,
                verdict_details TEXT,
                expected_json TEXT,
                actual_json TEXT,
                deviations_json TEXT,
                confidences_json TEXT,
                evidence_frame_path TEXT,
                evidence_overlay_path TEXT,
                frame_idx INTEGER,
                needs_review INTEGER DEFAULT 0,
                FOREIGN KEY (cycle_code) REFERENCES cycles(cycle_code) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS anomalies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                cycle_code TEXT NOT NULL,
                frame_idx INTEGER NOT NULL,
                timestamp_ms INTEGER NOT NULL,
                field_id TEXT NOT NULL,
                anomaly_type TEXT NOT NULL,
                severity TEXT NOT NULL,
                description TEXT NOT NULL,
                evidence_frame_path TEXT,
                FOREIGN KEY (cycle_code) REFERENCES cycles(cycle_code) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS events_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                cycle_code TEXT NOT NULL,
                timestamp_ms INTEGER NOT NULL,
                frame_idx INTEGER,
                level TEXT NOT NULL,
                field_id TEXT,
                message TEXT NOT NULL,
                FOREIGN KEY (cycle_code) REFERENCES cycles(cycle_code) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS batch_jobs (
                batch_id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                operator_id TEXT NOT NULL,
                program_id TEXT NOT NULL,
                panel_config_id TEXT NOT NULL,
                total_files INTEGER NOT NULL,
                completed_files INTEGER DEFAULT 0,
                failed_files INTEGER DEFAULT 0,
                status TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS batch_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                batch_id TEXT NOT NULL,
                filename TEXT NOT NULL,
                status TEXT NOT NULL,
                cycle_code TEXT,
                overall_verdict TEXT,
                error_message TEXT,
                FOREIGN KEY (batch_id) REFERENCES batch_jobs(batch_id) ON DELETE CASCADE
            );
            """
        )


def save_cycle_result(
    cycle_meta: dict[str, Any],
    steps: list[dict[str, Any]],
    anomalies: list[dict[str, Any]],
    events: list[dict[str, Any]],
) -> None:
    init_db()
    with get_conn() as conn:
        code = cycle_meta["cycle_code"]
        conn.execute("DELETE FROM cycle_steps WHERE cycle_code = ?", (code,))
        conn.execute("DELETE FROM anomalies WHERE cycle_code = ?", (code,))
        conn.execute("DELETE FROM events_log WHERE cycle_code = ?", (code,))
        conn.execute("DELETE FROM cycles WHERE cycle_code = ?", (code,))

        conn.execute(
            """
            INSERT INTO cycles (
                cycle_code, program_id, program_name, panel_config_id, source_type, source_target,
                operator_id, shift_name, algorithm_version, started_at, finished_at, status,
                overall_verdict, gyro_started_ms, gyro_finished_ms, gyro_status,
                frames_processed, avg_frame_ms, avg_confidence, closed_automatically, azimuth_deg,
                summary_json, program_snapshot_json, panel_snapshot_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                code,
                cycle_meta["program_id"],
                cycle_meta["program_name"],
                cycle_meta["panel_config_id"],
                cycle_meta["source_type"],
                cycle_meta["source_target"],
                cycle_meta["operator_id"],
                cycle_meta["shift_name"],
                cycle_meta["algorithm_version"],
                cycle_meta["started_at"],
                cycle_meta["finished_at"],
                cycle_meta["status"],
                cycle_meta["overall_verdict"],
                cycle_meta.get("gyro_started_ms"),
                cycle_meta.get("gyro_finished_ms"),
                cycle_meta.get("gyro_status"),
                cycle_meta.get("frames_processed", 0),
                cycle_meta.get("avg_frame_ms", 0.0),
                cycle_meta.get("avg_confidence", 0.0),
                1 if cycle_meta.get("closed_automatically", True) else 0,
                cycle_meta.get("azimuth_deg"),
                json.dumps(cycle_meta.get("summary", {}), ensure_ascii=False),
                json.dumps(cycle_meta.get("program_snapshot", {}), ensure_ascii=False),
                json.dumps(cycle_meta.get("panel_snapshot", {}), ensure_ascii=False),
            ),
        )

        for st in steps:
            conn.execute(
                """
                INSERT INTO cycle_steps (
                    cycle_code, step_id, step_name, command_sent, started_ms, finished_ms, duration_ms,
                    verdict, verdict_details, expected_json, actual_json, deviations_json, confidences_json,
                    evidence_frame_path, evidence_overlay_path, frame_idx, needs_review
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    code,
                    st["step_id"],
                    st["step_name"],
                    st.get("command_sent"),
                    st.get("started_ms"),
                    st.get("finished_ms"),
                    st.get("duration_ms"),
                    st["verdict"],
                    st.get("verdict_details", ""),
                    json.dumps(st.get("expected", {}), ensure_ascii=False),
                    json.dumps(st.get("actual", {}), ensure_ascii=False),
                    json.dumps(st.get("deviations", {}), ensure_ascii=False),
                    json.dumps(st.get("confidences", {}), ensure_ascii=False),
                    st.get("evidence_frame_path"),
                    st.get("evidence_overlay_path"),
                    st.get("frame_idx"),
                    1 if st.get("needs_review") else 0,
                ),
            )

        for an in anomalies:
            conn.execute(
                """
                INSERT INTO anomalies (
                    cycle_code, frame_idx, timestamp_ms, field_id, anomaly_type, severity, description, evidence_frame_path
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    code,
                    an["frame_idx"],
                    an["timestamp_ms"],
                    an["field_id"],
                    an["anomaly_type"],
                    an["severity"],
                    an["description"],
                    an.get("evidence_frame_path"),
                ),
            )

        for ev in events:
            conn.execute(
                """
                INSERT INTO events_log (cycle_code, timestamp_ms, frame_idx, level, field_id, message)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    code,
                    ev["timestamp_ms"],
                    ev.get("frame_idx"),
                    ev["level"],
                    ev.get("field_id"),
                    ev["message"],
                ),
            )


def list_cycles(limit: int = 100) -> list[dict[str, Any]]:
    init_db()
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT cycle_code, program_id, program_name, panel_config_id, source_type, source_target,
                   operator_id, shift_name, algorithm_version, started_at, finished_at, status,
                   overall_verdict, gyro_started_ms, gyro_finished_ms, gyro_status,
                   frames_processed, avg_frame_ms, avg_confidence, closed_automatically, azimuth_deg
            FROM cycles ORDER BY started_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        result = []
        for r in rows:
            d = dict(r)
            d["closed_automatically"] = bool(d["closed_automatically"])
            anom_cnt = conn.execute("SELECT COUNT(*) FROM anomalies WHERE cycle_code = ?", (d["cycle_code"],)).fetchone()[0]
            step_cnt = conn.execute("SELECT COUNT(*) FROM cycle_steps WHERE cycle_code = ?", (d["cycle_code"],)).fetchone()[0]
            d["anomalies_count"] = anom_cnt
            d["steps_count"] = step_cnt
            result.append(d)
        return result


def get_cycle_detail(cycle_code: str) -> dict[str, Any] | None:
    init_db()
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM cycles WHERE cycle_code = ?", (cycle_code,)).fetchone()
        if row is None:
            return None
        d = dict(row)
        d["closed_automatically"] = bool(d["closed_automatically"])
        d["summary"] = json.loads(d.pop("summary_json") or "{}")
        d["program_snapshot"] = json.loads(d.pop("program_snapshot_json") or "{}")
        d["panel_snapshot"] = json.loads(d.pop("panel_snapshot_json") or "{}")

        steps = []
        for sr in conn.execute("SELECT * FROM cycle_steps WHERE cycle_code = ? ORDER BY step_id ASC", (cycle_code,)).fetchall():
            sd = dict(sr)
            sd["expected"] = json.loads(sd.pop("expected_json") or "{}")
            sd["actual"] = json.loads(sd.pop("actual_json") or "{}")
            sd["deviations"] = json.loads(sd.pop("deviations_json") or "{}")
            sd["confidences"] = json.loads(sd.pop("confidences_json") or "{}")
            sd["needs_review"] = bool(sd["needs_review"])
            steps.append(sd)

        anomalies = [
            dict(ar)
            for ar in conn.execute("SELECT * FROM anomalies WHERE cycle_code = ? ORDER BY timestamp_ms ASC", (cycle_code,)).fetchall()
        ]
        events = [
            dict(er)
            for er in conn.execute("SELECT * FROM events_log WHERE cycle_code = ? ORDER BY id ASC", (cycle_code,)).fetchall()
        ]
        d["steps"] = steps
        d["anomalies"] = anomalies
        d["events"] = events
        return d
