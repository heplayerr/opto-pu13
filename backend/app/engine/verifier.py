"""Модуль сверки распознанных показаний с матрицей ожидаемых значений и допусками."""
import re
from typing import Any

from ..cv.recognizer import FieldReading


def parse_dms_to_deg(val: str) -> float | None:
    """Преобразует строку вида 57°59'55\"00 или 012°17'43\" в градусы."""
    if not val or "?" in val or val == "Н/Д":
        return None
    m = re.match(r"^\s*(-?\d{1,3})°(\d{2})'(\d{2})\"(\d{2})?\s*$", val)
    if not m:
        return None
    deg = int(m.group(1))
    mins = int(m.group(2))
    secs = int(m.group(3))
    hundredths = int(m.group(4)) if m.group(4) else 0
    sign = -1.0 if deg < 0 else 1.0
    return sign * (abs(deg) + mins / 60.0 + (secs + hundredths / 100.0) / 3600.0)


def parse_float(val: str) -> float | None:
    if not val or "?" in val or val == "Н/Д":
        return None
    cleaned = val.replace("м", "").replace(" ", "").replace(",", ".").strip()
    try:
        return float(cleaned)
    except ValueError:
        return None


def verify_step(
    step_cfg: dict[str, Any],
    readings: dict[str, FieldReading],
    timed_out: bool = False,
) -> dict[str, Any]:
    """
    Сверяет показания кадра с требованиями шага программы цикла.
    Возвращает вердикт: «соответствует», «расхождение», «не удалось прочитать», «ожидание сорвалось по таймауту».
    """
    if timed_out:
        return {
            "verdict": "ожидание сорвалось по таймауту",
            "verdict_details": f"Истёк таймаут {step_cfg.get('timeout_sec', 60)} с ожидания состояния '{step_cfg.get('expected_state')}'",
            "expected": step_cfg.get("expected_fields", {}),
            "actual": {k: r.value for k, r in readings.items()},
            "deviations": {},
            "confidences": {k: r.confidence for k, r in readings.items()},
            "needs_review": True,
        }

    expected_fields: dict[str, Any] = step_cfg.get("expected_fields", {})
    actual_map = {k: r.value for k, r in readings.items()}
    conf_map = {k: r.confidence for k, r in readings.items()}
    deviations: dict[str, Any] = {}
    mismatches: list[str] = []
    unreadable: list[str] = []
    needs_review = False

    for fid, rule in expected_fields.items():
        r = readings.get(fid)
        if r is None:
            unreadable.append(f"{fid}: поле отсутствует в конфигурации")
            continue
        if r.needs_review:
            needs_review = True
        if "?" in r.value or (r.is_empty and rule.get("expected") != ""):
            unreadable.append(f"{fid}: не удалось прочитать (got='{r.value}', conf={int(r.confidence*100)}%)")
            continue

        match_mode = rule.get("match", "exact")
        exp_val = rule.get("expected")

        if match_mode == "exact":
            if r.value != str(exp_val):
                mismatches.append(f"{fid}: ожидалось '{exp_val}', фактически '{r.value}'")
                deviations[fid] = {"expected": exp_val, "actual": r.value, "deviation": "несовпадение", "tolerance": "exact"}
        elif match_mode == "prefix":
            if not r.value.startswith(str(exp_val)):
                mismatches.append(f"{fid}: ожидался префикс '{exp_val}', фактически '{r.value}'")
                deviations[fid] = {"expected": exp_val, "actual": r.value, "deviation": "несовпадение", "tolerance": "prefix"}
        elif match_mode == "contains":
            if str(exp_val).lower() not in r.value.lower():
                mismatches.append(f"{fid}: ожидалось содержание '{exp_val}', фактически '{r.value}'")
                deviations[fid] = {"expected": exp_val, "actual": r.value, "deviation": "несовпадение", "tolerance": "contains"}
        elif match_mode == "dms":
            exp_deg = parse_dms_to_deg(str(exp_val))
            act_deg = parse_dms_to_deg(r.value)
            tol = float(rule.get("tolerance_deg", 0.05))
            if act_deg is None or exp_deg is None:
                unreadable.append(f"{fid}: некорректный формат DMS '{r.value}'")
            else:
                diff = abs(act_deg - exp_deg)
                # Для курса учитываем переход через 360°
                if fid == "course" and diff > 180.0:
                    diff = 360.0 - diff
                deviations[fid] = {
                    "expected": exp_val,
                    "actual": r.value,
                    "deviation": round(diff, 4),
                    "tolerance": tol,
                    "unit": "°",
                }
                if diff > tol:
                    mismatches.append(f"{fid}: отклонение {diff:.4f}° > допуска {tol}° (задано {exp_val}, факт {r.value})")
        elif match_mode == "float":
            exp_f = float(exp_val)
            act_f = parse_float(r.value)
            tol = float(rule.get("tolerance", 1.0))
            if act_f is None:
                unreadable.append(f"{fid}: нечисловое значение '{r.value}'")
            else:
                diff = abs(act_f - exp_f)
                deviations[fid] = {
                    "expected": exp_f,
                    "actual": act_f,
                    "deviation": round(diff, 3),
                    "tolerance": tol,
                    "unit": "м",
                }
                if diff > tol:
                    mismatches.append(f"{fid}: отклонение {diff:.2f} > допуска {tol} (задано {exp_f}, факт {act_f})")

    if mismatches:
        verdict = "расхождение"
        details = "; ".join(mismatches)
    elif unreadable:
        verdict = "не удалось прочитать"
        details = "; ".join(unreadable)
        needs_review = True
    else:
        verdict = "соответствует"
        details = "Все поля шага в пределах допуска"

    return {
        "verdict": verdict,
        "verdict_details": details,
        "expected": expected_fields,
        "actual": actual_map,
        "deviations": deviations,
        "confidences": conf_map,
        "needs_review": needs_review,
    }
