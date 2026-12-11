"""Экспорт автопротокола цикла в CSV (UTF-8) и формирование самодостаточного ZIP-архива цикла."""
import csv
import io
import json
from pathlib import Path
from typing import Any
import zipfile

from ..config_loader import EVIDENCE_DIR


def build_protocol_csv(cycle: dict[str, Any]) -> bytes:
    """Генерирует таблицу протокола шагов в CSV (UTF-8 с BOM для корректного открытия в Excel)."""
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(
        [
            "Код цикла",
            "Шаг №",
            "Наименование шага",
            "Начало (мс)",
            "Конец (мс)",
            "Длительность (мс)",
            "Интервал видео",
            "Команда",
            "Поле",
            "Заданное значение",
            "Фактическое значение",
            "Отклонение",
            "Допуск",
            "Уверенность (%)",
            "Вердикт шага",
            "Детали вердикта",
            "Кадр-доказательство",
        ]
    )

    code = cycle["cycle_code"]
    for st in cycle.get("steps", []):
        interval = f"{(st.get('started_ms') or 0)/1000:.2f}s - {(st.get('finished_ms') or 0)/1000:.2f}s"
        ev_link = st.get("evidence_overlay_path") or st.get("evidence_frame_path") or ""
        actual: dict[str, Any] = st.get("actual", {})
        expected: dict[str, Any] = st.get("expected", {})
        deviations: dict[str, Any] = st.get("deviations", {})
        confs: dict[str, Any] = st.get("confidences", {})

        # Выводим все поля из expected + ключевые фактические поля
        fields_to_dump = list(dict.fromkeys(list(expected.keys()) + list(actual.keys())))
        if not fields_to_dump:
            writer.writerow(
                [
                    code,
                    st["step_id"],
                    st["step_name"],
                    st.get("started_ms", 0),
                    st.get("finished_ms", 0),
                    st.get("duration_ms", 0),
                    interval,
                    st.get("command_sent") or "",
                    "-",
                    "-",
                    "-",
                    "-",
                    "-",
                    0,
                    st["verdict"],
                    st.get("verdict_details", ""),
                    ev_link,
                ]
            )
            continue

        for fid in fields_to_dump:
            exp_rule = expected.get(fid, {})
            exp_val = exp_rule.get("expected", "") if isinstance(exp_rule, dict) else exp_rule
            tol = ""
            if isinstance(exp_rule, dict):
                if "tolerance_deg" in exp_rule:
                    tol = f"±{exp_rule['tolerance_deg']}°"
                elif "tolerance" in exp_rule:
                    tol = f"±{exp_rule['tolerance']}"
                elif "match" in exp_rule:
                    tol = exp_rule["match"]
            dev_info = deviations.get(fid, {})
            dev_str = ""
            if isinstance(dev_info, dict) and "deviation" in dev_info:
                unit = dev_info.get("unit", "")
                dev_str = f"{dev_info['deviation']}{unit}"
            conf_pct = round(float(confs.get(fid, 0.0)) * 100.0, 1)

            writer.writerow(
                [
                    code,
                    st["step_id"],
                    st["step_name"],
                    st.get("started_ms", 0),
                    st.get("finished_ms", 0),
                    st.get("duration_ms", 0),
                    interval,
                    st.get("command_sent") or "",
                    fid,
                    exp_val,
                    actual.get(fid, ""),
                    dev_str,
                    tol,
                    conf_pct,
                    st["verdict"],
                    st.get("verdict_details", ""),
                    ev_link,
                ]
            )

    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def build_cycle_archive_zip(cycle: dict[str, Any]) -> bytes:
    """Формирует самодостаточный ZIP-архив цикла: протокол CSV, конфиг пульта, программа цикла, кадры-доказательства и логи."""
    code = cycle["cycle_code"]
    mem = io.BytesIO()
    with zipfile.ZipFile(mem, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{code}/protocol.csv", build_protocol_csv(cycle))
        zf.writestr(
            f"{code}/program.json",
            json.dumps(cycle.get("program_snapshot", {}), indent=2, ensure_ascii=False),
        )
        zf.writestr(
            f"{code}/panel_config.json",
            json.dumps(cycle.get("panel_snapshot", {}), indent=2, ensure_ascii=False),
        )

        meta_clean = {k: v for k, v in cycle.items() if k not in ("program_snapshot", "panel_snapshot")}
        zf.writestr(f"{code}/cycle_report.json", json.dumps(meta_clean, indent=2, ensure_ascii=False))

        ev_dir = EVIDENCE_DIR / code
        if ev_dir.exists():
            for p in sorted(ev_dir.iterdir()):
                if p.is_file():
                    zf.write(p, arcname=f"{code}/evidence/{p.name}")

    return mem.getvalue()
