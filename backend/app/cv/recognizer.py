"""Модуль распознавания числовых, текстовых полей, режимов и индикаторов ПУ-13 с оценкой достоверности."""
from dataclasses import dataclass, field
from pathlib import Path
import json
import re
from typing import Any
import cv2
import numpy as np

from ..config_loader import TEMPLATES_DIR, load_modes
from .preprocessor import extract_roi_binary


@dataclass
class FieldReading:
    field_id: str
    label: str
    value: str
    confidence: float
    needs_review: bool
    is_empty: bool = False
    partially_dimmed: bool = False
    label_present: bool = True
    format_valid: bool = True
    details: dict[str, Any] = field(default_factory=dict)


def _pad_resize(img: np.ndarray, target_w: int, target_h: int) -> np.ndarray:
    """Масштабирует глиф с сохранением пропорций (letterbox) и смыканием точек dot-matrix."""
    h, w = img.shape[:2]
    if h == 0 or w == 0:
        return np.zeros((target_h, target_w), dtype=np.uint8)
    solid = cv2.morphologyEx(img, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (2, 2)))
    scale = min(target_w / w, target_h / h)
    nw = max(1, int(round(w * scale)))
    nh = max(1, int(round(h * scale)))
    rs = cv2.resize(solid, (nw, nh), interpolation=cv2.INTER_AREA)
    canvas = np.zeros((target_h, target_w), dtype=np.uint8)
    ox = (target_w - nw) // 2
    oy = (target_h - nh) // 2
    canvas[oy:oy + nh, ox:ox + nw] = rs
    _, canvas = cv2.threshold(canvas, 65, 255, cv2.THRESH_BINARY)
    return canvas


def _match_score(img: np.ndarray, tpl: np.ndarray, preserve_aspect: bool = False) -> float:
    """Комбинированная оценка сходства (Dice + нормализованная корреляция) в [0, 1]."""
    th, tw = tpl.shape[:2]
    if preserve_aspect:
        rs_bin = _pad_resize(img, tw, th)
    else:
        solid = cv2.morphologyEx(img, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (2, 2)))
        rs = cv2.resize(solid, (tw, th), interpolation=cv2.INTER_AREA)
        _, rs_bin = cv2.threshold(rs, 65, 255, cv2.THRESH_BINARY)

    a = (rs_bin > 0).astype(np.float32)
    b = (tpl > 0).astype(np.float32)
    inter = float((a * b).sum())
    denom = float(a.sum() + b.sum())
    dice = (2.0 * inter / denom) if denom > 0 else 0.0

    # Нормированная кросс-корреляция
    a_mean = a - a.mean()
    b_mean = b - b.mean()
    na = float(np.linalg.norm(a_mean))
    nb = float(np.linalg.norm(b_mean))
    if na > 1e-6 and nb > 1e-6:
        ncc = float((a_mean * b_mean).sum() / (na * nb))
        ncc01 = max(0.0, (ncc + 1.0) / 2.0)
    else:
        ncc01 = 0.0

    return 0.55 * dice + 0.45 * ncc01


def _calibrate_confidence(raw_best: float, raw_second: float | None = None) -> float:
    """Калибрует сырой Dice+NCC растрового шрифта в вероятность уверенности с учётом отрыва (margin)."""
    if raw_best <= 0.0:
        return 0.0
    if raw_best < 0.48:
        return round(min(0.55, max(0.0, raw_best * 0.95)), 3)
    margin = max(0.0, raw_best - (raw_second if raw_second is not None and raw_second >= 0.0 else 0.42))
    # Для матричного шрифта после warpPerspective сырой score 0.62..0.82 при отрыве >0.08 соответствует 88..97%
    base = 0.58 + (raw_best - 0.48) * 1.15
    margin_boost = min(0.14, margin * 0.75)
    return round(min(0.99, max(0.0, base + margin_boost)), 3)


def _tight_crop(binary: np.ndarray) -> np.ndarray | None:
    if binary.size == 0:
        return None
    row_cnt = (binary > 0).sum(axis=1)
    col_cnt = (binary > 0).sum(axis=0)
    min_row_px = 3 if binary.shape[1] > 320 else 1
    ys = np.where(row_cnt >= min_row_px)[0]
    xs = np.where(col_cnt >= 1)[0]
    if len(ys) < 4 or len(xs) < 4:
        ys, xs = np.where(binary > 0)
        if len(xs) < 4:
            return None
        return binary[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    return binary[ys[0]:ys[-1] + 1, xs[0]:xs[-1] + 1]


def _segment_chars(binary: np.ndarray, min_w: int = 3, min_h: int = 8, merge_gap: int = 2) -> list[tuple[int, int, int, int, np.ndarray]]:
    """Сегментирует символы по вертикальной проекции."""
    if binary.size == 0:
        return []
    h, w = binary.shape
    active = (binary > 0).sum(axis=0) > 0

    spans: list[list[int]] = []
    in_s = False
    start = 0
    for x, val in enumerate(active):
        if val and not in_s:
            start = x
            in_s = True
        elif not val and in_s:
            spans.append([start, x])
            in_s = False
    if in_s:
        spans.append([start, w])

    merged: list[list[int]] = []
    for sp in spans:
        if merged and sp[0] - merged[-1][1] <= merge_gap:
            merged[-1][1] = sp[1]
        else:
            merged.append(sp)

    out = []
    for x1, x2 in merged:
        if x2 - x1 < min_w:
            continue
        sub = binary[:, x1:x2]
        ys = np.where(sub.sum(axis=1) > 0)[0]
        if len(ys) == 0:
            continue
        y1, y2 = int(ys[0]), int(ys[-1]) + 1
        if y2 - y1 < min_h:
            continue
        out.append((x1, y1, x2, y2, binary[y1:y2, x1:x2]))
    return out


class PU13Recognizer:
    """Распознаватель растровых полей пульта ПУ-13 на базе библиотеки эталонов и словарей."""

    ALGORITHM_VERSION = "pu13-hybrid-template-v1.0"

    def __init__(self, templates_dir: Path | None = None) -> None:
        self.templates_dir = templates_dir or TEMPLATES_DIR
        self.modes = load_modes()
        self.large_digits = self._load_folder("large_digits")
        self.small_digits = self._load_folder("small_digits")
        self.states = self._load_folder("states")
        self.modes_tpl = self._load_folder("modes")
        self.flags = self._load_folder("flags")
        self.warnings = self._load_folder("warnings")
        self.menus = self._load_folder("menus")
        menu_idx_path = self.templates_dir / "menu_index.json"
        self.menu_names = (
            json.loads(menu_idx_path.read_text(encoding="utf-8"))
            if menu_idx_path.exists()
            else {}
        )

    def _load_folder(self, sub: str) -> dict[str, np.ndarray]:
        folder = self.templates_dir / sub
        res: dict[str, np.ndarray] = {}
        if not folder.exists():
            return res
        for p in sorted(folder.glob("*.png")):
            img = cv2.imread(str(p), cv2.IMREAD_GRAYSCALE)
            if img is not None:
                res[p.stem] = img
        return res

    def _classify_digit(
        self,
        glyph: np.ndarray,
        scale: str = "large",
        allowed: set[str] | None = None,
    ) -> tuple[str, float, float]:
        bank = self.large_digits if scale == "large" else self.small_digits
        if not bank:
            return "?", 0.0, 0.0
        gh, gw = glyph.shape[:2]
        ar = gw / max(1.0, gh)
        best_ch = "?"
        best_sc = -1.0
        second_sc = -1.0
        for ch, tpl in bank.items():
            if allowed is not None and ch not in allowed:
                continue
            sc = _match_score(glyph, tpl, preserve_aspect=False)
            # Учёт узости цифры '1' (у '1' ar ~0.35..0.52, у остальных ~0.58..0.75)
            if ch == "1" and ar < 0.54:
                sc += 0.14
            elif ch == "1" and ar > 0.60:
                sc -= 0.12
            elif ch != "1" and ar < 0.48:
                sc -= 0.12
            if sc > best_sc:
                second_sc = best_sc
                best_sc = sc
                best_ch = ch
            elif sc > second_sc:
                second_sc = sc
        raw_conf = min(0.99, max(0.0, best_sc + min(0.08, max(0.0, (best_sc - second_sc) * 0.4))))
        cal_conf = _calibrate_confidence(best_sc, second_sc)
        if raw_conf < 0.58:
            cal_conf = min(cal_conf, 0.48)
        return best_ch, raw_conf, cal_conf

    def _match_region_dict(
        self,
        roi: np.ndarray,
        bank: dict[str, np.ndarray],
        soft_edge: bool = False,
    ) -> tuple[str, float, float]:
        tight = _tight_crop(roi)
        if tight is None or not bank:
            return "", 0.0, 0.0
        best_k = ""
        best_sc = -1.0
        second_sc = -1.0
        th_roi, tw_roi = tight.shape[:2]
        roi_ar = tw_roi / max(1.0, th_roi)
        for k, tpl in bank.items():
            tpl_ar = tpl.shape[1] / max(1.0, tpl.shape[0])
            # Штрафуем сильное расхождение соотношения сторон (например БИН vs БИН+СНС)
            ar_ratio = min(roi_ar, tpl_ar) / max(roi_ar, tpl_ar, 1e-6)
            if soft_edge:
                th, tw = tpl.shape[:2]
                a = cv2.GaussianBlur(
                    cv2.resize(tight, (tw, th), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0,
                    (5, 3),
                    0,
                )
                b = cv2.GaussianBlur(tpl.astype(np.float32) / 255.0, (5, 3), 0)
                a_m, b_m = a - a.mean(), b - b.mean()
                na, nb = float(np.linalg.norm(a_m)), float(np.linalg.norm(b_m))
                ncc01 = max(0.0, (float((a_m * b_m).sum() / (na * nb)) + 1.0) / 2.0) if (na > 1e-6 and nb > 1e-6) else 0.0
                inter = float(np.minimum(a, b).sum())
                denom = float(a.sum() + b.sum())
                sdice = (2.0 * inter / denom) if denom > 0 else 0.0
                base_sc = 0.50 * sdice + 0.50 * ncc01
            else:
                base_sc = _match_score(tight, tpl)
            sc = base_sc * (0.7 + 0.3 * ar_ratio)
            if sc > best_sc:
                second_sc = best_sc
                best_sc = sc
                best_k = k
            elif sc > second_sc:
                second_sc = sc
        raw_sc = min(0.99, max(0.0, best_sc))
        cal_sc = _calibrate_confidence(best_sc, second_sc if len(bank) > 1 else None)
        return best_k, raw_sc, cal_sc

    def _check_nd(self, roi: np.ndarray) -> float:
        tpl = self.flags.get("Н_Д")
        tight = _tight_crop(roi)
        if tpl is None or tight is None:
            return 0.0
        ar_roi = tight.shape[1] / max(1.0, tight.shape[0])
        # "Н/Д" заметно компактнее, чем полная координата из 8-9 цифр
        if ar_roi > 3.2:
            return 0.0
        return _match_score(tight, tpl)

    def _read_digits_with_gaps(
        self,
        roi: np.ndarray,
        expected_count: int,
        scale: str = "large",
        min_h: int = 20,
        max_x_frac: float = 1.0,
        filter_colon: bool = False,
        allowed_per_pos: list[set[str] | None] | None = None,
    ) -> tuple[list[str], list[float], bool]:
        """Читает цифры в ROI, обнаруживает пропущенные/погасшие разряды по зазорам и низкой плотности."""
        if max_x_frac < 1.0:
            roi = roi[:, : max(4, int(roi.shape[1] * max_x_frac))]
        # Для мелких цифр используем вертикальное смыкание 1x2, чтобы не склеивать соседние цифры по X
        work_roi = roi
        if scale == "small":
            work_roi = cv2.morphologyEx(roi, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (1, 2)))
        chars = _segment_chars(work_roi, min_w=5 if scale == "large" else 4, min_h=min_h, merge_gap=1)

        max_ch = max((c[3] - c[1] for c in chars), default=0)
        # Отфильтровываем знаки препинания (в т.ч. двоеточие в поле времени) и разделяем слияния цифр
        digit_boxes = []
        for x1, y1, x2, y2, g in chars:
            cw, ch = x2 - x1, y2 - y1
            if scale == "large" and ch < 22:
                continue
            if scale == "small":
                if ch < max(12, int(max_ch * 0.78)) or cw < 5:
                    continue
                if filter_colon and cw <= 10 and ch < max_ch * 0.90:
                    continue
            if scale == "large" and cw > 35 and cw < 85:
                mid = (x1 + x2) // 2
                digit_boxes.append((x1, y1, mid, y2, work_roi[y1:y2, x1:mid]))
                digit_boxes.append((mid, y1, x2, y2, work_roi[y1:y2, mid:x2]))
            elif scale == "small" and cw > 28 and cw < 55:
                mid = (x1 + x2) // 2
                digit_boxes.append((x1, y1, mid, y2, work_roi[y1:y2, x1:mid]))
                digit_boxes.append((mid, y1, x2, y2, work_roi[y1:y2, mid:x2]))
            else:
                digit_boxes.append((x1, y1, x2, y2, g))

        if not digit_boxes:
            return ["?"] * expected_count, [0.0] * expected_count, True

        # Проверяем на пропущенный/погасший разряд: если нашли меньше цифр, чем ожидается
        partially_dimmed = False
        digits: list[str] = []
        confs: list[float] = []
        widths = [b[2] - b[0] for b in digit_boxes]
        med_w = float(np.median(widths)) if widths else 18.0

        # Если цифр меньше ожидаемого — ищем аномально широкий промежуток, где погас разряд
        if len(digit_boxes) < expected_count:
            partially_dimmed = True
            for i, (x1, y1, x2, y2, g) in enumerate(digit_boxes):
                if i > 0:
                    prev_x2 = digit_boxes[i - 1][2]
                    gap = x1 - prev_x2
                    # Нормальный зазор между цифрами ~4-16px (или ~22-34px через знак °/'/"),
                    # погасший разряд даёт дыру > 1.8 * med_w
                    if gap > med_w * 1.9 and len(digits) < expected_count:
                        digits.append("?")
                        confs.append(0.15)
                pos = len(digits)
                al = allowed_per_pos[pos] if (allowed_per_pos and pos < len(allowed_per_pos)) else None
                ch, raw_cf, cf = self._classify_digit(g, scale=scale, allowed=al)
                # Если у найденного символа подозрительно мало пикселей (частично погасший разряд)
                fill_ratio = float((g > 0).mean())
                if fill_ratio < 0.14 or raw_cf < 0.58:
                    partially_dimmed = True
                    cf = min(cf, 0.45)
                digits.append(ch)
                confs.append(cf)
            while len(digits) < expected_count:
                digits.append("?")
                confs.append(0.15)
        else:
            # Берём ровно expected_count цифр (отбрасывая возможную единицу измерения 'м' справа)
            for idx_p, (x1, y1, x2, y2, g) in enumerate(digit_boxes[:expected_count]):
                al = allowed_per_pos[idx_p] if (allowed_per_pos and idx_p < len(allowed_per_pos)) else None
                ch, raw_cf, cf = self._classify_digit(g, scale=scale, allowed=al)
                fill_ratio = float((g > 0).mean())
                if fill_ratio < 0.14 or raw_cf < 0.50:
                    partially_dimmed = True
                    cf = min(cf, 0.48)
                digits.append(ch)
                confs.append(cf)

        return digits[:expected_count], confs[:expected_count], partially_dimmed

    def recognize_field(
        self,
        binary_display: np.ndarray,
        field_cfg: dict[str, Any],
        min_confidence: float = 0.65,
    ) -> FieldReading:
        fid = field_cfg["id"]
        label = field_cfg.get("label", fid)
        ftype = field_cfg.get("field_type", "text_dict")
        roi = extract_roi_binary(binary_display, field_cfg["quad"])
        density = float((roi > 0).mean())

        # Проверка подписи поля (для детектора пропадания подписи)
        label_present = True
        if field_cfg.get("label_quad"):
            lroi = extract_roi_binary(binary_display, field_cfg["label_quad"])
            label_present = float((lroi > 0).mean()) > 0.012

        value = ""
        conf = 0.0
        is_empty = density < 0.008
        partially_dimmed = False

        if ftype == "flag":
            if is_empty:
                value, conf = "", 0.96
            else:
                k, raw_sc, cal_sc = self._match_region_dict(roi, {"БВК": self.flags["БВК"]} if "БВК" in self.flags else {})
                if raw_sc >= 0.52:
                    value, conf = "БВК", cal_sc
                else:
                    value, conf = "", max(0.75, 1.0 - raw_sc)

        elif ftype == "warning":
            tight_w = _tight_crop(roi)
            if is_empty or tight_w is None or tight_w.shape[0] < 10:
                value, conf = "", 0.97
            else:
                k, raw_sc, cal_sc = self._match_region_dict(roi, self.warnings)
                mapped = "!" if k == "EXCL" else k
                if raw_sc >= 0.52:
                    value, conf = mapped, cal_sc
                else:
                    value, conf = "?", raw_sc

        elif ftype == "mnsto_mode":
            if is_empty:
                value, conf = "", 0.20
            else:
                k, _, cal_sc = self._match_region_dict(roi, self.modes_tpl)
                value, conf = k, cal_sc

        elif ftype == "state":
            if is_empty:
                value, conf = "", 0.15
            else:
                # Разделяем слова внутри state по широкому пробелу (ВЫСТАВКА + 08м имеют 2 слова, ОЖИДАНИЕ/НАВИГАЦИЯ — 1 слово)
                words = _segment_chars(roi, min_w=12, min_h=12, merge_gap=10)
                k_full, raw_full, cal_full = self._match_region_dict(
                    roi,
                    {k: v for k, v in self.states.items() if k in ("ОЖИДАНИЕ", "НАВИГАЦИЯ")},
                )
                raw_vyst = 0.0
                cal_vyst = 0.0
                if len(words) >= 2 and "ВЫСТАВКА" in self.states:
                    _, raw_vyst, cal_vyst = self._match_region_dict(words[0][4], {"ВЫСТАВКА": self.states["ВЫСТАВКА"]})
                    # Небольшой структурный бонус за 2 слова ("ВЫСТАВКА" + "XXм")
                    raw_vyst = min(0.99, raw_vyst + 0.08)
                    cal_vyst = min(0.99, cal_vyst + 0.05)
                elif "ВЫСТАВКА" in self.states:
                    left_roi = roi[:, : int(roi.shape[1] * 0.68)]
                    _, raw_vyst, cal_vyst = self._match_region_dict(left_roi, {"ВЫСТАВКА": self.states["ВЫСТАВКА"]})

                if raw_vyst >= raw_full and raw_vyst >= 0.52:
                    right_roi = words[1][4] if len(words) >= 2 else roi[:, int(roi.shape[1] * 0.68):]
                    # Допустимые минуты берутся из внешнего справочника modes.json (ВЫСТАВКА 01м..08м)
                    vyst_mins = [
                        k.split()[1][:2]
                        for k in self.modes.get("states", {}).keys()
                        if k.startswith("ВЫСТАВКА ") and len(k.split()) > 1
                    ]
                    al_m0 = {m[0] for m in vyst_mins if len(m) == 2} or {"0"}
                    al_m1 = {m[1] for m in vyst_mins if len(m) == 2} or {str(i) for i in range(1, 9)}
                    digs, dconfs, dim = self._read_digits_with_gaps(
                        right_roi,
                        expected_count=2,
                        scale="small",
                        min_h=12,
                        max_x_frac=0.72,
                        allowed_per_pos=[al_m0, al_m1],
                    )
                    mins_str = "".join(digs)
                    value = f"ВЫСТАВКА {mins_str}м"
                    conf = min(cal_vyst, float(np.mean(dconfs)) if dconfs else cal_vyst)
                    partially_dimmed = dim
                else:
                    value, conf = k_full, cal_full

        elif ftype == "text_dict":
            if is_empty:
                value, conf = "", 0.25
            else:
                k, _, cal_sc = self._match_region_dict(roi, self.menus, soft_edge=True)
                value = self.menu_names.get(k, k)
                conf = cal_sc

        elif ftype == "time":
            if is_empty:
                value, conf = "", 0.15
            else:
                digs, dconfs, dim = self._read_digits_with_gaps(
                    roi,
                    expected_count=4,
                    scale="small",
                    min_h=12,
                    filter_colon=True,
                    allowed_per_pos=[{"0", "1", "2"}, None, {"0", "1", "2", "3", "4", "5"}, None],
                )
                value = f"{digs[0]}{digs[1]}:{digs[2]}{digs[3]}"
                conf = float(np.min(dconfs)) if dconfs else 0.0
                partially_dimmed = dim

        elif ftype in ("dms_lat", "dms_lon", "dms_course", "altitude", "number"):
            if is_empty:
                value, conf = "", 0.20
            else:
                nd_sc = self._check_nd(roi)
                if nd_sc >= 0.62:
                    value, conf = "Н/Д", _calibrate_confidence(nd_sc)
                elif ftype == "dms_lat":
                    digs, dconfs, dim = self._read_digits_with_gaps(roi, expected_count=8, scale="large", min_h=22)
                    value = f"{digs[0]}{digs[1]}°{digs[2]}{digs[3]}'{digs[4]}{digs[5]}\"{digs[6]}{digs[7]}"
                    conf = (0.35 * float(np.min(dconfs)) + 0.65 * float(np.mean(dconfs))) if dconfs else 0.0
                    partially_dimmed = dim
                elif ftype == "dms_lon":
                    digs, dconfs, dim = self._read_digits_with_gaps(roi, expected_count=9, scale="large", min_h=22)
                    value = f"{digs[0]}{digs[1]}{digs[2]}°{digs[3]}{digs[4]}'{digs[5]}{digs[6]}\"{digs[7]}{digs[8]}"
                    conf = (0.35 * float(np.min(dconfs)) + 0.65 * float(np.mean(dconfs))) if dconfs else 0.0
                    partially_dimmed = dim
                elif ftype == "dms_course":
                    digs, dconfs, dim = self._read_digits_with_gaps(roi, expected_count=7, scale="large", min_h=22)
                    value = f"{digs[0]}{digs[1]}{digs[2]}°{digs[3]}{digs[4]}'{digs[5]}{digs[6]}\""
                    conf = (0.35 * float(np.min(dconfs)) + 0.65 * float(np.mean(dconfs))) if dconfs else 0.0
                    partially_dimmed = dim
                elif ftype == "altitude":
                    # Отсекаем правую букву "м" (она за x > 0.78 внутри ROI высоты)
                    digs, dconfs, dim = self._read_digits_with_gaps(roi, expected_count=5, scale="large", min_h=22, max_x_frac=0.78)
                    value = f"{digs[0]}{digs[1]}{digs[2]}{digs[3]}.{digs[4]}"
                    conf = (0.35 * float(np.min(dconfs)) + 0.65 * float(np.mean(dconfs))) if dconfs else 0.0
                    partially_dimmed = dim
                else:
                    chars = _segment_chars(roi, min_w=5, min_h=16, merge_gap=3)
                    digs, dconfs = [], []
                    for _, _, _, _, g in chars:
                        ch, _, cf = self._classify_digit(g, scale=field_cfg.get("font_scale", "large"))
                        digs.append(ch)
                        dconfs.append(cf)
                    value = "".join(digs)
                    conf = float(np.min(dconfs)) if dconfs else 0.0

        # Проверка соответствия формату из внешнего JSON-конфига
        fmt_regex = field_cfg.get("format_regex")
        format_valid = True
        if fmt_regex and value:
            format_valid = bool(re.match(fmt_regex, value))
        if "?" in value:
            format_valid = False

        needs_review = (conf < min_confidence) or partially_dimmed or (not format_valid and not is_empty)
        return FieldReading(
            field_id=fid,
            label=label,
            value=value,
            confidence=round(float(conf), 3),
            needs_review=needs_review,
            is_empty=is_empty,
            partially_dimmed=partially_dimmed,
            label_present=label_present,
            format_valid=format_valid,
            details={"pixel_density": round(density, 4)},
        )

    def recognize_all(self, binary_display: np.ndarray, panel_config: dict[str, Any]) -> dict[str, FieldReading]:
        min_conf = float(panel_config.get("min_confidence", 0.65))
        readings: dict[str, FieldReading] = {}
        for fcfg in panel_config.get("fields", []):
            reading = self.recognize_field(binary_display, fcfg, min_confidence=min_conf)
            readings[reading.field_id] = reading
        return readings
