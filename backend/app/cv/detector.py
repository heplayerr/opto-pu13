"""Модуль поиска области индикатора ПУ-13, отсечения ложных кадров и выпрямления перспективы."""
from dataclasses import dataclass
from typing import Any
import cv2
import numpy as np


@dataclass
class DetectionResult:
    detected: bool
    confidence: float
    reason: str
    quad: list[list[float]] | None  # 4 точки в координатах исходного кадра (TL, TR, BR, BL)
    warped: np.ndarray | None       # Выпрямленный канонический кадр дисплея (W x H)
    angle_deg: float
    buttons: dict[str, dict[str, Any]]
    homography: np.ndarray | None = None


def _order_quad(pts: np.ndarray) -> np.ndarray:
    """Упорядочивает 4 точки четырёхугольника в порядок TL, TR, BR, BL."""
    pts = np.asarray(pts, dtype=np.float32).reshape(4, 2)
    s = pts.sum(axis=1)
    diff = np.diff(pts, axis=1).reshape(4)
    tl = pts[np.argmin(s)]
    br = pts[np.argmax(s)]
    tr = pts[np.argmin(diff)]
    bl = pts[np.argmax(diff)]
    return np.array([tl, tr, br, bl], dtype=np.float32)


def _green_signal(bgr: np.ndarray) -> np.ndarray:
    """Вычисляет карту зелёного свечения VFD-индикатора ПУ-13 (нейтральный серый/белый дают 0)."""
    b, g, r = cv2.split(bgr.astype(np.float32))
    return np.clip(g - 0.5 * r - 0.5 * b, 0.0, 255.0)


def _fine_align_display(warped: np.ndarray, target_w: int, target_h: int) -> tuple[np.ndarray, float]:
    """Точная доводка границ выпрямленного дисплея по горизонтальным линиям-разделителям и границам текста."""
    h, w = warped.shape[:2]
    gscore = _green_signal(warped)
    max_g = float(gscore.max())
    if max_g < 18.0:
        return warped, 0.0

    # Удаляем мягкий фоновый блик перед поиском активных границ
    k_bg = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31))
    tophat = cv2.morphologyEx(gscore, cv2.MORPH_TOPHAT, k_bg)
    th_max = float(tophat.max())
    if th_max < 15.0:
        return warped, 0.0

    active = (tophat > max(18.0, th_max * 0.22)).astype(np.uint8)
    # Ищем ограничивающий прямоугольник реального растра дисплея (отбрасывая крайние шумовые пиксели)
    row_frac = active.mean(axis=1)
    col_frac = active.mean(axis=0)

    active_rows = np.where(row_frac > 0.012)[0]
    active_cols = np.where(col_frac > 0.015)[0]
    if len(active_rows) < 10 or len(active_cols) < 30:
        return warped, 0.0

    # Оцениваем наличие характерных горизонтальных разделительных линий в верхней/нижней зоне
    sep_score = 0.0
    upper_zone = row_frac[int(h * 0.14):int(h * 0.30)]
    lower_zone = row_frac[int(h * 0.68):int(h * 0.86)]
    if upper_zone.size > 0 and float(upper_zone.max()) > 0.35:
        sep_score += 0.5
    if lower_zone.size > 0 and float(lower_zone.max()) > 0.35:
        sep_score += 0.5

    # Если обнаружены небольшие чёрные поля корпуса вокруг активного растра — аккуратно подрезаем с каноническим отступом
    y_top, y_bot = int(active_rows[0]), int(active_rows[-1])
    x_left, x_right = int(active_cols[0]), int(active_cols[-1])

    # Канонические отступы текста от краёв экрана ПУ-13: ~1.5% слева/справа, ~3.5% сверху/снизу
    content_w = max(1, x_right - x_left)
    content_h = max(1, y_bot - y_top)
    if content_w > w * 0.55 and content_h > h * 0.55:
        pad_x = int(round(content_w * 0.018))
        pad_y = int(round(content_h * 0.042))
        nx1 = max(0, x_left - pad_x)
        nx2 = min(w, x_right + pad_x)
        ny1 = max(0, y_top - pad_y)
        ny2 = min(h, y_bot + pad_y)
        # Применяем подрезку только если она реально улучшает заполнение (поля > 2%)
        if (nx1 > 3 or (w - nx2) > 3 or ny1 > 2 or (h - ny2) > 2) and (nx2 - nx1) > w * 0.65 and (ny2 - ny1) > h * 0.65:
            cropped = warped[ny1:ny2, nx1:nx2]
            warped = cv2.resize(cropped, (target_w, target_h), interpolation=cv2.INTER_LINEAR)

    return warped, sep_score


def _detect_panel_buttons(
    frame_bgr: np.ndarray,
    H_inv: np.ndarray | None,
    canonical_w: int,
    canonical_h: int,
    panel_config: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """Определяет состояние кнопок панели (погашена / подсвечена / нажата), если корпус виден в кадре."""
    buttons_cfg = panel_config.get("panel_buttons") or []
    if H_inv is None or not buttons_cfg:
        return {}

    fh, fw = frame_bgr.shape[:2]
    hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
    result: dict[str, dict[str, Any]] = {}

    for btn in buttons_cfg:
        bid = btn["id"]
        rx1, ry1, rx2, ry2 = btn["rel_to_display"]
        pts = np.array(
            [
                [rx1 * canonical_w, ry1 * canonical_h],
                [rx2 * canonical_w, ry1 * canonical_h],
                [rx2 * canonical_w, ry2 * canonical_h],
                [rx1 * canonical_w, ry2 * canonical_h],
            ],
            dtype=np.float32,
        ).reshape(-1, 1, 2)
        proj = cv2.perspectiveTransform(pts, H_inv).reshape(4, 2)
        xs = np.clip(proj[:, 0], 0, fw - 1)
        ys = np.clip(proj[:, 1], 0, fh - 1)
        x1, x2 = int(xs.min()), int(xs.max())
        y1, y2 = int(ys.min()), int(ys.max())
        if x2 - x1 < 8 or y2 - y1 < 8:
            result[bid] = {"label": btn.get("label", bid), "state": "out_of_frame", "confidence": 0.0}
            continue

        patch_hsv = hsv[y1:y2, x1:x2]
        patch_bgr = frame_bgr[y1:y2, x1:x2]
        mean_v = float(patch_hsv[:, :, 2].mean())
        mean_s = float(patch_hsv[:, :, 1].mean())
        green_hi = float((patch_bgr[:, :, 1] > 180).mean())
        # Классификация состояния кнопки: подсвечена / нажата / погашена
        if mean_v > 145 and mean_s > 95:
            state = "подсвечена"
            conf = min(0.98, 0.72 + (mean_s / 255.0) * 0.25)
        elif green_hi > 0.12 or (mean_v > 115 and mean_s > 60):
            state = "нажата"
            conf = 0.80
        else:
            state = "погашена"
            conf = 0.85
        result[bid] = {"label": btn.get("label", bid), "state": state, "confidence": round(conf, 3)}

    return result


def detect_display(frame_bgr: np.ndarray, panel_config: dict[str, Any]) -> DetectionResult:
    """Находит область индикатора ПУ-13, отсекает ложные кадры и выпрямляет перспективу."""
    if frame_bgr is None or frame_bgr.size == 0:
        return DetectionResult(False, 0.0, "Пустой кадр", None, None, 0.0, {})

    fh, fw = frame_bgr.shape[:2]
    target_w = int(panel_config.get("canonical_width", 880))
    target_h = int(panel_config.get("canonical_height", 228))

    gscore = _green_signal(frame_bgr)
    green_mask = (gscore > 20.0) & (frame_bgr[:, :, 1] > 42)
    green_ratio_total = float(green_mask.mean())

    # 1. Быстрое отсечение ложных кадров (пустой стол, лицо, выключенный дисплей)
    if green_ratio_total < 0.0008 or int(green_mask.sum()) < 180:
        return DetectionResult(
            detected=False,
            confidence=0.0,
            reason="Индикатор не обнаружен (отсутствует свечение дисплея ПУ-13)",
            quad=None,
            warped=None,
            angle_deg=0.0,
            buttons={},
        )

    # 2. Поиск тёмного прямоугольного окна дисплея (отдельно от зелёной кнопки "Вкл" на корпусе!)
    hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
    # Включаем тёмные пиксели экрана и зелёные символы на тёмном фоне (исключая яркую сплошную кнопку "Вкл")
    dark_mask = hsv[:, :, 2] < 82
    local_dark = cv2.blur(dark_mask.astype(np.float32), (17, 17)) > 0.25
    display_green_mask = green_mask & local_dark

    dark_or_green = (dark_mask | display_green_mask).astype(np.uint8) * 255
    k_open = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    k_close = cv2.getStructuringElement(cv2.MORPH_RECT, (9, 9))
    cleaned = cv2.morphologyEx(dark_or_green, cv2.MORPH_OPEN, k_open)
    cleaned = cv2.morphologyEx(cleaned, cv2.MORPH_CLOSE, k_close)

    contours, _ = cv2.findContours(cleaned, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contours_list, _ = cv2.findContours(cleaned, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)

    best_candidate = None
    best_score = -1.0
    total_disp_green_px = float(display_green_mask.sum())

    def evaluate_rect(rect, source_tag: str, contour_area: float | None = None) -> None:
        nonlocal best_candidate, best_score
        (cx, cy), (rw, rh), angle = rect
        if rw < 60 or rh < 20:
            return
        if rw < rh:
            rw, rh = rh, rw
            angle = angle + 90.0
        if angle > 45.0:
            angle -= 90.0
        elif angle < -45.0:
            angle += 90.0

        # По ТЗ поворот до ±15°, даём запас до ±25°
        if abs(angle) > 25.0:
            return
        aspect = rw / max(1.0, rh)
        # Экран ПУ-13 имеет соотношение сторон ~3.8..4.2 (корпус пульта ~2.45 — отсекается)
        if aspect < 2.95 or aspect > 5.0:
            return

        rect_area = rw * rh
        if contour_area is not None and (contour_area / max(1.0, rect_area)) < 0.72:
            return

        area_ratio = rect_area / float(fw * fh)
        if area_ratio < 0.02 or area_ratio > 0.99:
            return

        box = cv2.boxPoints(((cx, cy), (rw, rh), angle))
        quad = _order_quad(box)
        mask = np.zeros((fh, fw), dtype=np.uint8)
        cv2.fillConvexPoly(mask, quad.astype(np.int32), 255)
        inside_px = float((mask > 0).sum())
        if inside_px < 1000:
            return

        inside_green = float((display_green_mask & (mask > 0)).sum())
        green_coverage = inside_green / max(1.0, total_disp_green_px)
        green_density = inside_green / inside_px
        dark_density = float(((hsv[:, :, 2] < 98) & (mask > 0)).sum()) / inside_px

        if inside_green < 150 or green_coverage < 0.60 or green_density < 0.010 or green_density > 0.50 or dark_density < 0.55:
            return

        aspect_fit = max(0.0, 1.0 - abs(aspect - 3.95) / 1.4)
        score = green_coverage * 0.40 + aspect_fit * 0.35 + dark_density * 0.25
        if source_tag == "dark_window":
            score += 0.10
        if score > best_score:
            best_score = score
            best_candidate = (quad, angle, score, green_density, dark_density)

    for cnt in list(contours) + list(contours_list):
        area = cv2.contourArea(cnt)
        if area < fw * fh * 0.015:
            continue
        rect = cv2.minAreaRect(cnt)
        evaluate_rect(rect, "dark_window", contour_area=area)

    # 3. Запасной вариант: группировка облака зелёных символов на тёмном фоне
    if best_candidate is None and total_disp_green_px >= 150:
        g_u8 = display_green_mask.astype(np.uint8) * 255
        k_merge = cv2.getStructuringElement(cv2.MORPH_RECT, (max(15, fw // 32), max(9, fh // 28)))
        g_blob = cv2.morphologyEx(g_u8, cv2.MORPH_CLOSE, k_merge)
        g_cnts, _ = cv2.findContours(g_blob, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if g_cnts:
            pts = np.vstack(g_cnts)
            rect = cv2.minAreaRect(pts)
            (cx, cy), (rw, rh), ang = rect
            if rw < rh:
                rw, rh = rh, rw
                ang += 90.0
            rect_exp = ((cx, cy), (rw * 1.04, rh * 1.08), ang)
            evaluate_rect(rect_exp, "green_cloud", contour_area=None)

    if best_candidate is None:
        return DetectionResult(
            detected=False,
            confidence=0.0,
            reason="Индикатор не обнаружен (прямоугольная область дисплея ПУ-13 не найдена)",
            quad=None,
            warped=None,
            angle_deg=0.0,
            buttons={},
        )

    quad, angle_deg, base_score, green_density, dark_density = best_candidate
    dst = np.array(
        [[0, 0], [target_w - 1, 0], [target_w - 1, target_h - 1], [0, target_h - 1]],
        dtype=np.float32,
    )
    H = cv2.getPerspectiveTransform(quad, dst)
    warped = cv2.warpPerspective(frame_bgr, H, (target_w, target_h), flags=cv2.INTER_LINEAR)

    # Точная доводка границ + проверка структуры строк индикатора
    warped, sep_score = _fine_align_display(warped, target_w, target_h)
    final_conf = min(0.99, round(base_score * 0.78 + sep_score * 0.22, 3))

    # Проверка, что на выпрямленном изображении реально есть структурированный текст индикатора
    g_w = _green_signal(warped)
    if float((g_w > 18.0).mean()) < 0.008 or final_conf < 0.42:
        return DetectionResult(
            detected=False,
            confidence=round(final_conf, 3),
            reason="Индикатор не подтверждён после выпрямления перспективы",
            quad=None,
            warped=None,
            angle_deg=0.0,
            buttons={},
        )

    # Определяем состояние кнопок панели, если корпус помещается вокруг дисплея
    H_inv = None
    try:
        H_inv = np.linalg.inv(H)
    except np.linalg.LinAlgError:
        H_inv = None
    buttons = _detect_panel_buttons(frame_bgr, H_inv, target_w, target_h, panel_config)

    return DetectionResult(
        detected=True,
        confidence=final_conf,
        reason="OK",
        quad=[[round(float(x), 1), round(float(y), 1)] for x, y in quad],
        warped=warped,
        angle_deg=round(float(angle_deg), 2),
        buttons=buttons,
        homography=H,
    )
