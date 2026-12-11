"""Препроцессинг канонического кадра индикатора ПУ-13: подавление бликов, полос развёртки и бинаризация."""
import cv2
import numpy as np


def preprocess_display(warped_bgr: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """
    Приводит выпрямленный кадр к каноническому монохромному растру.
    Использует яркостной зелёный канал (устойчив к 4:2:0 сжатию MP4/RTSP) + top-hat против бликов.
    Возвращает (enhanced_gray, binary_mask).
    """
    # Яркостной зелёный канал сохраняет полную чёткость при 4:2:0 видеосжатии (MP4/H.264/RTSP)
    g_chan = warped_bgr[:, :, 1].astype(np.float32)

    # Морфологический top-hat убирает плавные засветки и блики на стекле индикатора
    k_bg = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (35, 35))
    tophat = cv2.morphologyEx(g_chan, cv2.MORPH_TOPHAT, k_bg)

    # Лёгкая компенсация горизонтальных полос развёртки без размытия символов
    max_v = float(np.percentile(tophat, 99.6))
    if max_v < 18.0:
        empty = np.zeros(warped_bgr.shape[:2], dtype=np.uint8)
        return empty, empty

    norm = np.clip(tophat / max_v * 255.0, 0, 255).astype(np.uint8)
    otsu_t, _ = cv2.threshold(norm, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    t = max(58, min(int(otsu_t * 0.92), 125))
    binary = (norm >= t).astype(np.uint8) * 255

    # Удаляем две горизонтальные разделительные линии ПУ-13, чтобы они никогда не склеивали ROI
    h, w = binary.shape
    row_fill = (binary > 0).mean(axis=1)
    for y_start, y_end in ((int(h * 0.14), int(h * 0.28)), (int(h * 0.70), int(h * 0.86))):
        sep_rows = np.where(row_fill[y_start:y_end] > 0.58)[0] + y_start
        for r in sep_rows:
            binary[max(0, r - 1):min(h, r + 2), :] = 0

    return norm, binary


def extract_roi_binary(binary_display: np.ndarray, quad_norm: list[list[float]]) -> np.ndarray:
    """Вырезает ROI по четырёхугольнику (нормализованные координаты 0..1) и автоинвертирует подсвеченный пункт."""
    h, w = binary_display.shape[:2]
    pts = np.array([[p[0] * w, p[1] * h] for p in quad_norm], dtype=np.float32)
    x1 = max(0, int(np.floor(pts[:, 0].min())))
    y1 = max(0, int(np.floor(pts[:, 1].min())))
    x2 = min(w, int(np.ceil(pts[:, 0].max())))
    y2 = min(h, int(np.ceil(pts[:, 1].max())))
    if x2 <= x1 or y2 <= y1:
        return np.zeros((1, 1), dtype=np.uint8)

    # Если ROI задан как наклонный 4-угольник — выпрямляем его в прямоугольник
    rw = max(4, x2 - x1)
    rh = max(4, y2 - y1)
    is_axis_aligned = (
        abs(pts[0, 1] - pts[1, 1]) < 1.5
        and abs(pts[2, 1] - pts[3, 1]) < 1.5
        and abs(pts[0, 0] - pts[3, 0]) < 1.5
        and abs(pts[1, 0] - pts[2, 0]) < 1.5
    )
    if is_axis_aligned:
        roi = binary_display[y1:y2, x1:x2].copy()
    else:
        dst = np.array([[0, 0], [rw - 1, 0], [rw - 1, rh - 1], [0, rh - 1]], dtype=np.float32)
        M = cv2.getPerspectiveTransform(pts, dst)
        roi = cv2.warpPerspective(binary_display, M, (rw, rh), flags=cv2.INTER_NEAREST)

    # Если пункт подсвечен инверсией (зелёная плашка + чёрный текст) — инвертируем
    if float((roi > 0).mean()) > 0.48:
        roi = 255 - roi
    return roi
