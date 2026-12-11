"""Движок проведения цикла испытаний ПУ-13: контроль ГК, сверка шагов, кадры-доказательства и повтор шагов."""
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
import uuid
import cv2
import numpy as np

from ..config_loader import (
    EVIDENCE_DIR,
    load_cycle_program,
    load_panel_config,
)
from ..cv import FrameAnalysis, FramePipeline, PU13Recognizer
from ..cv.recognizer import FieldReading
from ..database import get_cycle_detail, save_cycle_result
from ..sources import open_source
from .anomaly_detector import AnomalyDetector
from .panel_adapter import PanelCommandAdapter
from .verifier import parse_dms_to_deg, verify_step


def _save_evidence(
    cycle_code: str,
    tag: str,
    raw_frame: np.ndarray,
    overlay_frame: np.ndarray,
) -> tuple[str, str]:
    folder = EVIDENCE_DIR / cycle_code
    folder.mkdir(parents=True, exist_ok=True)
    raw_name = f"{tag}_raw.jpg"
    ov_name = f"{tag}_overlay.jpg"
    cv2.imwrite(str(folder / raw_name), raw_frame, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
    cv2.imwrite(str(folder / ov_name), overlay_frame, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
    return f"/static/evidence/{cycle_code}/{raw_name}", f"/static/evidence/{cycle_code}/{ov_name}"


def _stabilize_readings(window: list[FrameAnalysis]) -> dict[str, FieldReading]:
    """Мажоритарно-медианная стабилизация показаний по группе кадров шага (убирает одиночные помехи сжатия)."""
    if not window:
        return {}
    all_fids = list(window[-1].fields.keys())
    stabilized: dict[str, FieldReading] = {}
    for fid in all_fids:
        samples = [fa.fields[fid] for fa in window if fid in fa.fields]
        if not samples:
            continue
        # Взвешенное голосование по значениям с приоритетом уверенных и валидных кадров
        counts: Counter[str] = Counter()
        for s in samples:
            weight = 2 if (s.format_valid and not s.partially_dimmed and s.confidence >= 0.6) else 1
            counts[s.value] += weight
        best_val = counts.most_common(1)[0][0]
        matching = [s for s in samples if s.value == best_val]
        best_sample = max(matching, key=lambda x: x.confidence)
        stabilized[fid] = best_sample
    return stabilized


def _step_matches_frame(step_cfg: dict[str, Any], analysis: FrameAnalysis) -> bool:
    if not analysis.detected:
        return False
    exp_state = step_cfg.get("expected_state")
    if not exp_state:
        return True
    cur_state = analysis.fields.get("state").value if "state" in analysis.fields else ""
    if exp_state == "ВЫСТАВКА":
        return cur_state.startswith("ВЫСТАВКА")
    return cur_state == exp_state


class CycleRunner:
    def __init__(self, pipeline: FramePipeline | None = None) -> None:
        self.pipeline = pipeline or FramePipeline()
        self.adapter = PanelCommandAdapter()

    def run_cycle(
        self,
        source_type: str,
        source_target: str,
        program_id: str,
        panel_config_id: str | None = None,
        operator_id: str = "engineer_01",
        shift_name: str = "Смена 1",
        start_step_id: int = 1,
        frame_step: int = 2,
        existing_cycle_code: str | None = None,
        rerun_step_id: int | None = None,
        on_frame: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        program = load_cycle_program(program_id)
        p_cfg_id = panel_config_id or program.get("panel_config_id", "pu13_default")
        panel_cfg = load_panel_config(p_cfg_id)

        cycle_code = existing_cycle_code or f"PU13-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4].upper()}"
        started_at = datetime.now(timezone.utc).isoformat()

        # Если выполняется повторный прогон отдельного шага — сохраняем уже накопленные шаги цикла
        preserved_steps: dict[int, dict[str, Any]] = {}
        if existing_cycle_code and rerun_step_id is not None:
            prev = get_cycle_detail(existing_cycle_code)
            if prev:
                for st in prev.get("steps", []):
                    if st["step_id"] != rerun_step_id:
                        preserved_steps[st["step_id"]] = st

        steps_cfg = [s for s in program.get("steps", []) if s["step_id"] >= start_step_id]
        if rerun_step_id is not None:
            steps_cfg = [s for s in program.get("steps", []) if s["step_id"] == rerun_step_id]

        events: list[dict[str, Any]] = []
        anomalies: list[dict[str, Any]] = []
        anom_detector = AnomalyDetector()

        frames_processed = 0
        detected_frames = 0
        total_ms_list: list[float] = []
        conf_list: list[float] = []

        gyro_started_ms: int | None = None
        gyro_finished_ms: int | None = None
        gyro_aborted = False

        # Буфер кадров по каждому шагу цикла
        step_windows: dict[int, list[tuple[FrameAnalysis, np.ndarray]]] = {s["step_id"]: [] for s in steps_cfg}
        step_commands: dict[int, str | None] = {}
        cur_step_pos = 0
        last_analysis: FrameAnalysis | None = None
        last_raw: np.ndarray | None = None

        events.append(
            {
                "timestamp_ms": 0,
                "frame_idx": 0,
                "level": "info",
                "field_id": None,
                "message": f"Старт цикла {cycle_code} по программе '{program['name']}' (источник: {source_type})",
            }
        )

        # Отправка команды первого шага, если она требуется
        if steps_cfg and steps_cfg[0].get("command"):
            rcpt = self.adapter.send_command(steps_cfg[0]["command"])
            step_commands[steps_cfg[0]["step_id"]] = rcpt.command
            events.append({"timestamp_ms": 0, "frame_idx": 0, "level": "info", "field_id": None, "message": rcpt.description})

        with open_source(source_type, source_target) as src:
            for pkt in src.frames(step=max(1, frame_step)):
                analysis = self.pipeline.process(pkt.image, panel_cfg, pkt.frame_idx, pkt.timestamp_ms)
                frames_processed += 1
                total_ms_list.append(analysis.timings_ms["total_ms"])
                last_analysis = analysis
                last_raw = pkt.image

                if not analysis.detected:
                    if frames_processed in (1, 10, 25):
                        events.append(
                            {
                                "timestamp_ms": pkt.timestamp_ms,
                                "frame_idx": pkt.frame_idx,
                                "level": "error",
                                "field_id": "display",
                                "message": f"Кадр #{pkt.frame_idx}: {analysis.detection_reason}",
                            }
                        )
                    if on_frame:
                        on_frame({"cycle_code": cycle_code, "analysis": analysis.to_dict(), "current_step": None})
                    continue

                detected_frames += 1
                for r in analysis.fields.values():
                    conf_list.append(r.confidence)

                # Контроль гирокомпасирования по видеопотоку
                cur_state = analysis.fields["state"].value if "state" in analysis.fields else ""
                if cur_state.startswith("ВЫСТАВКА"):
                    if gyro_started_ms is None:
                        gyro_started_ms = pkt.timestamp_ms
                        events.append(
                            {
                                "timestamp_ms": pkt.timestamp_ms,
                                "frame_idx": pkt.frame_idx,
                                "level": "info",
                                "field_id": "state",
                                "message": f"Команда ГК принята пультом: обнаружен режим '{cur_state}'",
                            }
                        )
                elif cur_state == "НАВИГАЦИЯ" and gyro_started_ms is not None and gyro_finished_ms is None:
                    gyro_finished_ms = pkt.timestamp_ms
                    events.append(
                        {
                            "timestamp_ms": pkt.timestamp_ms,
                            "frame_idx": pkt.frame_idx,
                            "level": "info",
                            "field_id": "state",
                            "message": f"Гирокомпасирование успешно завершено: переход в 'НАВИГАЦИЯ' (длительность {(gyro_finished_ms - gyro_started_ms)/1000:.2f} с)",
                        }
                    )
                elif cur_state == "ОЖИДАНИЕ" and gyro_started_ms is not None and gyro_finished_ms is None:
                    gyro_aborted = True

                # Детектор аномалий без правил на поле
                found_anoms = anom_detector.inspect(analysis)
                for an in found_anoms:
                    ov = self.pipeline.render_overlay(analysis, panel_cfg, pkt.image)
                    _, ov_url = _save_evidence(cycle_code, f"anom_f{pkt.frame_idx}_{an['field_id']}_{an['anomaly_type']}", pkt.image, ov)
                    an["evidence_frame_path"] = ov_url
                    anomalies.append(an)
                    events.append(
                        {
                            "timestamp_ms": pkt.timestamp_ms,
                            "frame_idx": pkt.frame_idx,
                            "level": "error" if an["severity"] == "critical" else "warning",
                            "field_id": an["field_id"],
                            "message": f"Кадр #{pkt.frame_idx} [{an['field_id']}]: {an['description']}",
                        }
                    )

                # Привязка кадра к текущему или следующему шагу программы цикла
                if cur_step_pos < len(steps_cfg):
                    cur_scfg = steps_cfg[cur_step_pos]
                    if _step_matches_frame(cur_scfg, analysis):
                        step_windows[cur_scfg["step_id"]].append((analysis, pkt.image))
                    # Проверяем переход к следующему шагу
                    if cur_step_pos + 1 < len(steps_cfg):
                        next_scfg = steps_cfg[cur_step_pos + 1]
                        # Для соседних шагов с одинаковым ожидаемым состоянием (например ВЫСТАВКА старт -> отсчёт)
                        same_state = cur_scfg.get("expected_state") == next_scfg.get("expected_state")
                        if (not same_state and _step_matches_frame(next_scfg, analysis)) or (
                            same_state and len(step_windows[cur_scfg["step_id"]]) >= 6 and _step_matches_frame(next_scfg, analysis)
                        ):
                            cur_step_pos += 1
                            if next_scfg.get("command"):
                                rcpt = self.adapter.send_command(next_scfg["command"])
                                step_commands[next_scfg["step_id"]] = rcpt.command
                                events.append(
                                    {
                                        "timestamp_ms": pkt.timestamp_ms,
                                        "frame_idx": pkt.frame_idx,
                                        "level": "info",
                                        "field_id": None,
                                        "message": rcpt.description,
                                    }
                                )
                            step_windows[next_scfg["step_id"]].append((analysis, pkt.image))

                if on_frame:
                    cur_sid = steps_cfg[cur_step_pos]["step_id"] if cur_step_pos < len(steps_cfg) else None
                    on_frame({"cycle_code": cycle_code, "analysis": analysis.to_dict(), "current_step": cur_sid})

        # Формируем итоговые вердикты по всем шагам цикла
        step_results: list[dict[str, Any]] = []
        azimuth_deg: float | None = None

        for scfg in steps_cfg:
            sid = scfg["step_id"]
            win = step_windows.get(sid, [])
            if not win:
                # Шаг не был достигнут (таймаут / индикатор не найден / срыв ГК)
                fallback_readings = last_analysis.fields if (last_analysis and last_analysis.detected) else {}
                ver = verify_step(scfg, fallback_readings, timed_out=True)
                raw_url, ov_url = None, None
                if last_raw is not None and last_analysis is not None:
                    ov = self.pipeline.render_overlay(last_analysis, panel_cfg, last_raw)
                    raw_url, ov_url = _save_evidence(cycle_code, f"step_{sid:02d}_timeout", last_raw, ov)
                step_results.append(
                    {
                        "step_id": sid,
                        "step_name": scfg["name"],
                        "command_sent": step_commands.get(sid) or scfg.get("command"),
                        "started_ms": last_analysis.timestamp_ms if last_analysis else 0,
                        "finished_ms": last_analysis.timestamp_ms if last_analysis else 0,
                        "duration_ms": 0,
                        "verdict": ver["verdict"],
                        "verdict_details": ver["verdict_details"],
                        "expected": ver["expected"],
                        "actual": ver["actual"],
                        "deviations": ver["deviations"],
                        "confidences": ver["confidences"],
                        "evidence_frame_path": raw_url,
                        "evidence_overlay_path": ov_url,
                        "frame_idx": last_analysis.frame_idx if last_analysis else 0,
                        "needs_review": True,
                    }
                )
                continue

            analyses_only = [w[0] for w in win]
            stabilized = _stabilize_readings(analyses_only)
            # Выбираем наиболее репрезентативный кадр для кадра-доказательства (из середины/конца шага)
            best_pair = max(
                win,
                key=lambda item: sum(r.confidence for r in item[0].fields.values()),
            )
            best_fa, best_raw = best_pair
            ov = self.pipeline.render_overlay(best_fa, panel_cfg, best_raw)
            raw_url, ov_url = _save_evidence(cycle_code, f"step_{sid:02d}", best_raw, ov)

            ver = verify_step(scfg, stabilized, timed_out=False)
            # Если в режиме НАВИГАЦИЯ прочитан курс — фиксируем азимут для аналитики повторяемости
            if stabilized.get("state") and stabilized["state"].value == "НАВИГАЦИЯ" and "course" in stabilized:
                az = parse_dms_to_deg(stabilized["course"].value)
                if az is not None:
                    azimuth_deg = round(az, 4)

            t_start = analyses_only[0].timestamp_ms
            t_end = analyses_only[-1].timestamp_ms
            step_results.append(
                {
                    "step_id": sid,
                    "step_name": scfg["name"],
                    "command_sent": step_commands.get(sid) or scfg.get("command"),
                    "started_ms": t_start,
                    "finished_ms": t_end,
                    "duration_ms": max(0, t_end - t_start),
                    "verdict": ver["verdict"],
                    "verdict_details": ver["verdict_details"],
                    "expected": ver["expected"],
                    "actual": ver["actual"],
                    "deviations": ver["deviations"],
                    "confidences": ver["confidences"],
                    "evidence_frame_path": raw_url,
                    "evidence_overlay_path": ov_url,
                    "frame_idx": best_fa.frame_idx,
                    "needs_review": ver["needs_review"],
                }
            )

        # Объединяем с сохранёнными шагами при повторном прогоне отдельного шага
        if preserved_steps:
            merged_by_id = dict(preserved_steps)
            for sr in step_results:
                merged_by_id[sr["step_id"]] = sr
            step_results = [merged_by_id[k] for k in sorted(merged_by_id.keys())]

        # Определяем общий статус ГК и общий вердикт цикла
        if detected_frames == 0:
            gyro_status = "индикатор не обнаружен"
            overall_verdict = "индикатор не обнаружен"
            closed_auto = False
        else:
            if gyro_finished_ms is not None:
                gyro_status = "успешно"
            elif gyro_aborted:
                gyro_status = "срыв ГК"
            elif gyro_started_ms is not None:
                gyro_status = "не завершено (таймаут)"
            else:
                gyro_status = "не запускалось"

            verdicts = [s["verdict"] for s in step_results]
            has_crit_anom = any(a["severity"] == "critical" for a in anomalies)
            if any(v == "расхождение" for v in verdicts) or gyro_aborted:
                overall_verdict = "расхождение"
            elif any(v == "ожидание сорвалось по таймауту" for v in verdicts):
                overall_verdict = "таймаут"
            elif any(v == "не удалось прочитать" for v in verdicts):
                overall_verdict = "требуется проверка"
            elif has_crit_anom:
                overall_verdict = "расхождение"
            else:
                overall_verdict = "соответствует"
            closed_auto = (overall_verdict == "соответствует") and not any(s["needs_review"] for s in step_results)

        avg_ms = round(sum(total_ms_list) / max(1, len(total_ms_list)), 2)
        avg_conf = round(sum(conf_list) / max(1, len(conf_list)), 3) if conf_list else 0.0

        cycle_meta = {
            "cycle_code": cycle_code,
            "program_id": program["id"],
            "program_name": program["name"],
            "panel_config_id": panel_cfg["id"],
            "source_type": source_type,
            "source_target": source_target,
            "operator_id": operator_id,
            "shift_name": shift_name,
            "algorithm_version": PU13Recognizer.ALGORITHM_VERSION,
            "started_at": started_at,
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "status": "completed",
            "overall_verdict": overall_verdict,
            "gyro_started_ms": gyro_started_ms,
            "gyro_finished_ms": gyro_finished_ms,
            "gyro_status": gyro_status,
            "frames_processed": frames_processed,
            "avg_frame_ms": avg_ms,
            "avg_confidence": avg_conf,
            "closed_automatically": closed_auto,
            "azimuth_deg": azimuth_deg,
            "summary": {
                "detected_frames": detected_frames,
                "detection_rate": round(detected_frames / max(1, frames_processed), 3),
                "anomalies_count": len(anomalies),
            },
            "program_snapshot": program,
            "panel_snapshot": panel_cfg,
        }

        save_cycle_result(cycle_meta, step_results, anomalies, events)
        return get_cycle_detail(cycle_code) or cycle_meta
