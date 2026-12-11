"""Универсальный детектор аномалий без заранее заданных правил под конкретное поле."""
from collections import deque
from typing import Any

from ..cv.pipeline import FrameAnalysis
from .verifier import parse_dms_to_deg, parse_float


def _to_numeric(field_id: str, value: str) -> float | None:
    if not value or "?" in value or value == "Н/Д":
        return None
    if "°" in value:
        return parse_dms_to_deg(value)
    return parse_float(value)


class AnomalyDetector:
    """
    Отслеживает по потоку кадров аномалии, не описанные программой цикла:
    - моргание и пропадание разрядов;
    - резкий перескок значения без смены режима;
    - дрейф показания без команды;
    - несоответствие поля формату;
    - пропадание подписи поля;
    - аварийный индикатор / срыв гирокомпасирования.
    """

    def __init__(self) -> None:
        self.prev_values: dict[str, str] = {}
        self.prev_numeric: dict[str, deque[float]] = {}
        self.prev_state: str = ""
        self.seen_gyro: bool = False
        self.warning_streak: int = 0
        self.flicker_streak: dict[str, int] = {}
        self.format_streak: dict[str, int] = {}
        self.reported_keys: set[tuple[str, str, int]] = set()

    def _emit_once(
        self,
        anomalies: list[dict[str, Any]],
        frame_idx: int,
        ts_ms: int,
        field_id: str,
        anomaly_type: str,
        severity: str,
        description: str,
        bucket_size: int = 12,
    ) -> None:
        key = (field_id, anomaly_type, frame_idx // bucket_size)
        if key in self.reported_keys:
            return
        self.reported_keys.add(key)
        anomalies.append(
            {
                "frame_idx": frame_idx,
                "timestamp_ms": ts_ms,
                "field_id": field_id,
                "anomaly_type": anomaly_type,
                "severity": severity,
                "description": description,
            }
        )

    def inspect(self, analysis: FrameAnalysis, command_active: bool = False) -> list[dict[str, Any]]:
        anomalies: list[dict[str, Any]] = []
        if not analysis.detected:
            return anomalies

        fidx = analysis.frame_idx
        ts = analysis.timestamp_ms
        cur_state = analysis.fields["state"].value if "state" in analysis.fields else ""
        state_changed = bool(self.prev_state and cur_state and cur_state != self.prev_state)

        # Контроль срыва гирокомпасирования (откат ВЫСТАВКА -> ОЖИДАНИЕ без перехода в НАВИГАЦИЯ)
        if cur_state.startswith("ВЫСТАВКА"):
            self.seen_gyro = True
        elif self.prev_state.startswith("ВЫСТАВКА") and cur_state == "ОЖИДАНИЕ":
            self._emit_once(
                anomalies,
                fidx,
                ts,
                "state",
                "gyro_abort",
                "critical",
                f"Срыв гирокомпасирования: переход из '{self.prev_state}' обратно в 'ОЖИДАНИЕ'",
                bucket_size=25,
            )

        for fid, r in analysis.fields.items():
            # 1. Аварийный индикатор / предупреждение (требуем подтверждение на 2 кадрах подряд против 1-кадрового шума)
            if fid == "warning":
                if r.value and r.value != "?" and r.confidence >= 0.55:
                    self.warning_streak += 1
                    if self.warning_streak >= 2:
                        self._emit_once(
                            anomalies,
                            fidx,
                            ts,
                            fid,
                            "warning_indicator",
                            "critical",
                            f"Зафиксирован аварийный индикатор/предупреждение: '{r.value}'",
                            bucket_size=20,
                        )
                else:
                    self.warning_streak = 0

            # 2. Моргание / пропадание разряда (антидребезг 3 кадра против кратковременного блика)
            if r.partially_dimmed or "?" in r.value:
                self.flicker_streak[fid] = self.flicker_streak.get(fid, 0) + 1
                if self.flicker_streak[fid] >= 3:
                    self._emit_once(
                        anomalies,
                        fidx,
                        ts,
                        fid,
                        "digit_flicker",
                        "warning",
                        f"Моргание или пропадание разряда в поле '{r.label}' (значение: '{r.value}', conf={int(r.confidence*100)}%)",
                    )
            else:
                self.flicker_streak[fid] = 0

            # 3. Несоответствие поля формату (требуем 2 кадра подряд против одиночного блика)
            if not r.format_valid and not r.is_empty and "?" not in r.value:
                self.format_streak[fid] = self.format_streak.get(fid, 0) + 1
                if self.format_streak[fid] >= 2:
                    self._emit_once(
                        anomalies,
                        fidx,
                        ts,
                        fid,
                        "format_mismatch",
                        "warning",
                        f"Несоответствие формату в поле '{r.label}': '{r.value}'",
                    )
            else:
                self.format_streak[fid] = 0

            # 4. Пропадание подписи поля (только на координатных экранах, когда само поле не пустое)
            if not r.label_present and not r.is_empty and cur_state in ("ОЖИДАНИЕ", "НАВИГАЦИЯ") and r.value != "Н/Д":
                self._emit_once(
                    anomalies,
                    fidx,
                    ts,
                    fid,
                    "missing_label",
                    "warning",
                    f"Пропадание подписи поля '{r.label}' на индикаторе",
                )

            # 5. Резкий перескок и дрейф числового показания без смены режима/команды
            num = _to_numeric(fid, r.value)
            if num is not None and not state_changed and not command_active:
                hist = self.prev_numeric.setdefault(fid, deque(maxlen=8))
                if len(hist) >= 2:
                    prev_v = hist[-1]
                    delta = abs(num - prev_v)
                    jump_thresh = 5.0 if fid == "course" else (15.0 if fid == "altitude" else 0.25)
                    # Исключаем переход из нулей при завершении ГК
                    if delta > jump_thresh and abs(prev_v) > 1e-4:
                        self._emit_once(
                            anomalies,
                            fidx,
                            ts,
                            fid,
                            "value_jump",
                            "critical",
                            f"Резкий перескок значения '{r.label}': {self.prev_values.get(fid, '')} → {r.value} (Δ={delta:.2f})",
                        )
                    elif len(hist) >= 6:
                        diffs = [hist[i + 1] - hist[i] for i in range(len(hist) - 1)]
                        if all(d > 0.05 for d in diffs) or all(d < -0.05 for d in diffs):
                            self._emit_once(
                                anomalies,
                                fidx,
                                ts,
                                fid,
                                "value_drift",
                                "warning",
                                f"Монотонный дрейф показания '{r.label}' без команды (Δ={hist[-1]-hist[0]:+.2f})",
                                bucket_size=25,
                            )
                hist.append(num)
            elif state_changed and fid in self.prev_numeric:
                self.prev_numeric[fid].clear()

            if r.value:
                self.prev_values[fid] = r.value

        if cur_state:
            self.prev_state = cur_state
        return anomalies
