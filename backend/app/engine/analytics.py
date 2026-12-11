"""Аналитика по испытаниям для руководителя: точность/полнота, длительность шагов, повторяемость азимута, смены."""
from collections import defaultdict
import json
import math
from typing import Any

from ..database import get_conn, init_db


def compute_analytics() -> dict[str, Any]:
    init_db()
    with get_conn() as conn:
        cycles = [dict(r) for r in conn.execute("SELECT * FROM cycles ORDER BY started_at ASC").fetchall()]
        steps = [dict(r) for r in conn.execute("SELECT * FROM cycle_steps").fetchall()]
        anomalies = [dict(r) for r in conn.execute("SELECT * FROM anomalies").fetchall()]

    total_cycles = len(cycles)
    auto_closed = sum(1 for c in cycles if c["closed_automatically"])
    auto_closed_pct = round(auto_closed / total_cycles * 100.0, 1) if total_cycles else 0.0

    # 1. Точность (ср. confidence + доля валидных) и полнота распознавания по полям
    field_confs: dict[str, list[float]] = defaultdict(list)
    field_total: dict[str, int] = defaultdict(int)
    field_read: dict[str, int] = defaultdict(int)
    field_mismatches: dict[str, int] = defaultdict(int)

    for st in steps:
        confs = json.loads(st["confidences_json"] or "{}")
        actual = json.loads(st["actual_json"] or "{}")
        devs = json.loads(st["deviations_json"] or "{}")
        for fid, val in actual.items():
            field_total[fid] += 1
            if "?" not in str(val):
                field_read[fid] += 1
            if fid in confs:
                field_confs[fid].append(float(confs[fid]))
        for fid, d in devs.items():
            if isinstance(d, dict):
                if d.get("deviation") == "несовпадение":
                    field_mismatches[fid] += 1
                elif isinstance(d.get("deviation"), (int, float)) and isinstance(d.get("tolerance"), (int, float)):
                    if float(d["deviation"]) > float(d["tolerance"]):
                        field_mismatches[fid] += 1

    fields_metrics = []
    for fid in sorted(field_total.keys()):
        confs_l = field_confs[fid]
        avg_c = round(sum(confs_l) / len(confs_l) * 100.0, 1) if confs_l else 0.0
        recall = round(field_read[fid] / max(1, field_total[fid]) * 100.0, 1)
        fields_metrics.append(
            {
                "field_id": fid,
                "precision_pct": avg_c,
                "recall_pct": recall,
                "mismatches": field_mismatches[fid],
                "samples": field_total[fid],
            }
        )

    # 2. Длительность шагов
    step_durs: dict[str, list[int]] = defaultdict(list)
    for st in steps:
        key = f"Шаг {st['step_id']}: {st['step_name'][:28]}"
        step_durs[key].append(int(st["duration_ms"] or 0))
    step_durations = [
        {
            "step": k,
            "avg_ms": round(sum(v) / len(v), 1),
            "max_ms": max(v),
            "count": len(v),
        }
        for k, v in step_durs.items()
    ]

    # 3. Повторяемость азимута (курса) от цикла к циклу
    azimuth_series = [
        {"cycle_code": c["cycle_code"], "azimuth_deg": c["azimuth_deg"], "started_at": c["started_at"]}
        for c in cycles
        if c["azimuth_deg"] is not None
    ]
    az_vals = [x["azimuth_deg"] for x in azimuth_series]
    if az_vals:
        az_mean = sum(az_vals) / len(az_vals)
        az_std = math.sqrt(sum((x - az_mean) ** 2 for x in az_vals) / len(az_vals))
        az_spread = max(az_vals) - min(az_vals)
    else:
        az_mean, az_std, az_spread = 0.0, 0.0, 0.0

    # 4. Статистика расхождений по сменам
    shift_stats_map: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "passed": 0, "mismatches": 0, "anomalies": 0})
    cycle_shift = {}
    for c in cycles:
        sh = c["shift_name"] or "Смена 1"
        cycle_shift[c["cycle_code"]] = sh
        shift_stats_map[sh]["total"] += 1
        if c["overall_verdict"] == "соответствует":
            shift_stats_map[sh]["passed"] += 1
        else:
            shift_stats_map[sh]["mismatches"] += 1
    for an in anomalies:
        sh = cycle_shift.get(an["cycle_code"], "Смена 1")
        shift_stats_map[sh]["anomalies"] += 1

    shifts = [{"shift": k, **v} for k, v in shift_stats_map.items()]

    # 5. Распределение аномалий по типам
    anom_by_type: dict[str, int] = defaultdict(int)
    for an in anomalies:
        anom_by_type[an["anomaly_type"]] += 1

    avg_frame_ms = round(sum(c["avg_frame_ms"] for c in cycles) / total_cycles, 2) if total_cycles else 0.0
    avg_conf_all = round(sum(c["avg_confidence"] for c in cycles) / total_cycles * 100.0, 1) if total_cycles else 0.0

    return {
        "kpis": {
            "total_cycles": total_cycles,
            "passed_cycles": sum(1 for c in cycles if c["overall_verdict"] == "соответствует"),
            "failed_cycles": sum(1 for c in cycles if c["overall_verdict"] != "соответствует"),
            "auto_closed_pct": auto_closed_pct,
            "avg_frame_ms": avg_frame_ms,
            "avg_confidence_pct": avg_conf_all,
            "total_anomalies": len(anomalies),
        },
        "fields_metrics": fields_metrics,
        "step_durations": step_durations,
        "azimuth_repeatability": {
            "mean_deg": round(az_mean, 4),
            "std_deg": round(az_std, 4),
            "spread_deg": round(az_spread, 4),
            "series": azimuth_series,
        },
        "shifts": shifts,
        "anomalies_by_type": [{"type": k, "count": v} for k, v in anom_by_type.items()],
    }
