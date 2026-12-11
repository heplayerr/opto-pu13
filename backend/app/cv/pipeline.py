"""Сквозной CV-конвейер обработки кадра с профилированием задержек и отрисовкой оверлея."""
from dataclasses import dataclass
import time
from typing import Any
import cv2
import numpy as np

from .detector import DetectionResult, detect_display
from .preprocessor import preprocess_display
from .recognizer import FieldReading, PU13Recognizer


@dataclass
class FrameAnalysis:
    frame_idx: int
    timestamp_ms: int
    detected: bool
    detection_confidence: float
    detection_reason: str
    angle_deg: float
    quad: list[list[float]] | None
    fields: dict[str, FieldReading]
    buttons: dict[str, dict[str, Any]]
    timings_ms: dict[str, float]
    warped_bgr: np.ndarray | None = None
    binary_display: np.ndarray | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "frame_idx": self.frame_idx,
            "timestamp_ms": self.timestamp_ms,
            "detected": self.detected,
            "detection_confidence": self.detection_confidence,
            "detection_reason": self.detection_reason,
            "angle_deg": self.angle_deg,
            "quad": self.quad,
            "buttons": self.buttons,
            "timings_ms": self.timings_ms,
            "fields": {
                fid: {
                    "field_id": r.field_id,
                    "label": r.label,
                    "value": r.value,
                    "confidence": r.confidence,
                    "needs_review": r.needs_review,
                    "is_empty": r.is_empty,
                    "partially_dimmed": r.partially_dimmed,
                    "label_present": r.label_present,
                    "format_valid": r.format_valid,
                }
                for fid, r in self.fields.items()
            },
        }


class FramePipeline:
    def __init__(self, recognizer: PU13Recognizer | None = None) -> None:
        self.recognizer = recognizer or PU13Recognizer()

    def process(
        self,
        frame_bgr: np.ndarray,
        panel_config: dict[str, Any],
        frame_idx: int = 0,
        timestamp_ms: int = 0,
    ) -> FrameAnalysis:
        t0 = time.perf_counter()
        det: DetectionResult = detect_display(frame_bgr, panel_config)
        t1 = time.perf_counter()

        if not det.detected or det.warped is None:
            return FrameAnalysis(
                frame_idx=frame_idx,
                timestamp_ms=timestamp_ms,
                detected=False,
                detection_confidence=det.confidence,
                detection_reason=det.reason,
                angle_deg=0.0,
                quad=None,
                fields={},
                buttons={},
                timings_ms={
                    "detect_ms": round((t1 - t0) * 1000.0, 2),
                    "preprocess_ms": 0.0,
                    "recognize_ms": 0.0,
                    "total_ms": round((t1 - t0) * 1000.0, 2),
                },
            )

        _, binary = preprocess_display(det.warped)
        t2 = time.perf_counter()
        readings = self.recognizer.recognize_all(binary, panel_config)
        t3 = time.perf_counter()

        return FrameAnalysis(
            frame_idx=frame_idx,
            timestamp_ms=timestamp_ms,
            detected=True,
            detection_confidence=det.confidence,
            detection_reason="OK",
            angle_deg=det.angle_deg,
            quad=det.quad,
            fields=readings,
            buttons=det.buttons,
            timings_ms={
                "detect_ms": round((t1 - t0) * 1000.0, 2),
                "preprocess_ms": round((t2 - t1) * 1000.0, 2),
                "recognize_ms": round((t3 - t2) * 1000.0, 2),
                "total_ms": round((t3 - t0) * 1000.0, 2),
            },
            warped_bgr=det.warped,
            binary_display=binary,
        )

    @staticmethod
    def render_overlay(
        analysis: FrameAnalysis,
        panel_config: dict[str, Any],
        raw_frame: np.ndarray | None = None,
    ) -> np.ndarray:
        """Рисует наглядный оверлей: выпрямленный растр с ROI и уверенностью (либо исходный кадр при отсутствии дисплея)."""
        if not analysis.detected or analysis.warped_bgr is None:
            if raw_frame is not None:
                vis = raw_frame.copy()
                cv2.rectangle(vis, (20, 20), (620, 82), (25, 25, 45), -1)
                cv2.rectangle(vis, (20, 20), (620, 82), (60, 70, 230), 2)
                cv2.putText(vis, "NO PU-13 DISPLAY DETECTED", (36, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (80, 90, 255), 2)
                return vis
            return np.zeros((228, 880, 3), dtype=np.uint8)

        vis = analysis.warped_bgr.copy()
        h, w = vis.shape[:2]
        for fcfg in panel_config.get("fields", []):
            fid = fcfg["id"]
            r = analysis.fields.get(fid)
            pts = np.array([[int(p[0] * w), int(p[1] * h)] for p in fcfg["quad"]], dtype=np.int32)
            if r is None:
                color = (140, 140, 140)
            elif r.needs_review or not r.format_valid:
                color = (0, 165, 255)  # оранжевый — требуется проверка человеком
            elif r.value == "" and fid == "warning":
                color = (120, 140, 120)
            elif fid == "warning" and r.value:
                color = (60, 60, 255)  # красный — предупреждение/неисправность
            else:
                color = (80, 235, 130)  # зелёный — уверенное чтение
            cv2.polylines(vis, [pts], True, color, 1, cv2.LINE_AA)
            if r is not None:
                tag = f"{fid}: {int(r.confidence * 100)}%"
                cv2.putText(vis, tag, (pts[0][0] + 2, max(11, pts[0][1] - 2)), cv2.FONT_HERSHEY_SIMPLEX, 0.34, color, 1, cv2.LINE_AA)
        return vis
