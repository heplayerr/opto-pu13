"""Автоматическое извлечение эталонных глифов и шаблонов состояний ПУ-13 из PDF-скриншотов."""
from pathlib import Path
import json
import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
IMG_DIR = ROOT / "data" / "pdf_images"
TPL_DIR = ROOT / "data" / "templates"


def extract_green_binary(bgr: np.ndarray) -> np.ndarray:
    """Извлекает чистую бинарную маску символов ПУ-13 из эталонного PDF-скриншота."""
    b, g, r = cv2.split(bgr.astype(np.float32))
    score = np.clip(g - 0.35 * r - 0.35 * b, 0, 255)
    max_val = float(score.max())
    if max_val < 20:
        return np.zeros(bgr.shape[:2], dtype=np.uint8)
    norm = (score / max_val * 255.0).astype(np.uint8)
    otsu_t, _ = cv2.threshold(norm, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    t = max(40, min(int(otsu_t), 120))
    binary = (norm >= t).astype(np.uint8) * 255
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (2, 2))
    return cv2.morphologyEx(binary, cv2.MORPH_CLOSE, kernel)


def crop_norm(img: np.ndarray, x1: float, y1: float, x2: float, y2: float) -> np.ndarray:
    h, w = img.shape[:2]
    return img[max(0, int(y1 * h)):min(h, int(y2 * h)), max(0, int(x1 * w)):min(w, int(x2 * w))]


def segment_chars(binary: np.ndarray, min_w: int = 3, min_h: int = 6, merge_gap: int = 2) -> list[tuple[int, int, int, int, np.ndarray]]:
    """Сегментирует символы по вертикальной проекции с объединением близких точек dot-matrix."""
    if binary.size == 0:
        return []
    # Горизонтальное смыкание только для поиска колонок символов (не портим саму маску)
    h, w = binary.shape
    col_sum = (binary > 0).sum(axis=0)
    active = col_sum > 0

    spans: list[list[int]] = []
    in_span = False
    start = 0
    for x, val in enumerate(active):
        if val and not in_span:
            start = x
            in_span = True
        elif not val and in_span:
            spans.append([start, x])
            in_span = False
    if in_span:
        spans.append([start, w])

    merged: list[list[int]] = []
    for sp in spans:
        if merged and sp[0] - merged[-1][1] <= merge_gap:
            merged[-1][1] = sp[1]
        else:
            merged.append(sp)

    results = []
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
        results.append((x1, y1, x2, y2, binary[y1:y2, x1:x2]))
    return results


def save_glyph(folder: Path, name: str, glyph: np.ndarray, size: tuple[int, int]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    resized = cv2.resize(glyph, size, interpolation=cv2.INTER_AREA)
    _, resized = cv2.threshold(resized, 90, 255, cv2.THRESH_BINARY)
    safe_name = name.replace("/", "_slash_").replace(":", "_colon_").replace('"', "_dquote_").replace("'", "_squote_").replace(".", "_dot_").replace("°", "_deg_").replace(" ", "_")
    cv2.imwrite(str(folder / f"{safe_name}.png"), resized)


def main() -> None:
    TPL_DIR.mkdir(parents=True, exist_ok=True)
    large_dir = TPL_DIR / "large_digits"
    small_dir = TPL_DIR / "small_digits"
    states_dir = TPL_DIR / "states"
    modes_dir = TPL_DIR / "modes"
    warnings_dir = TPL_DIR / "warnings"
    flags_dir = TPL_DIR / "flags"
    menus_dir = TPL_DIR / "menus"

    for d in (large_dir, small_dir, states_dir, modes_dir, warnings_dir, flags_dir, menus_dir):
        d.mkdir(parents=True, exist_ok=True)

    # 1. Извлекаем ВСЕ крупные цифры 0-9 из p16_i01 (57°59'55"00, 056°16'04"00, 012°17'43", 0123.5) и p22_i00 (06 431 494, 10 456 708)
    large_sources = [
        ("p16_i01_x235_882x227.jpeg", (0.095, 0.25, 0.485, 0.48), ["5", "7", "°", "5", "9", "'", "5", "5", '"', "0", "0"]),
        ("p16_i01_x235_882x227.jpeg", (0.095, 0.50, 0.485, 0.74), ["0", "5", "6", "°", "1", "6", "'", "0", "4", '"', "0", "0"]),
        ("p16_i01_x235_882x227.jpeg", (0.67, 0.25, 0.99, 0.48), ["0", "1", "2", "°", "1", "7", "'", "4", "3", '"']),
        ("p16_i01_x235_882x227.jpeg", (0.67, 0.50, 0.87, 0.74), ["0", "1", "2", "3", ".", "5"]),
        ("p22_i00_x289_884x224.jpeg", (0.07, 0.50, 0.43, 0.74), ["1", "0", "4", "5", "6", "7", "0", "8"]),
    ]

    large_collected: dict[str, list[np.ndarray]] = {}
    for fname, box, expected_chars in large_sources:
        img = cv2.imread(str(IMG_DIR / fname))
        roi = crop_norm(img, *box)
        bin_roi = extract_green_binary(roi)
        # Для крупных цифр высота >= 18px (знаки ° ' " . меньше по высоте, поэтому min_h=3)
        chars = segment_chars(bin_roi, min_w=2, min_h=3, merge_gap=3)
        # Фильтруем только цифры по высоте >= 24px (на 882x227 крупная цифра ~35-42px высотой)
        digit_chars = [c for c in chars if (c[3] - c[1]) >= 22]
        expected_digits = [ch for ch in expected_chars if ch.isdigit()]
        print(f"Large {fname} {box}: found {len(digit_chars)} tall glyphs vs {len(expected_digits)} digits (all={len(chars)})")
        if len(digit_chars) == len(expected_digits):
            for ch, (_, _, _, _, g) in zip(expected_digits, digit_chars):
                large_collected.setdefault(ch, []).append(g)

    for ch, glyphs in sorted(large_collected.items()):
        stack = [cv2.resize(g, (20, 32), interpolation=cv2.INTER_AREA).astype(np.float32) for g in glyphs]
        avg = (np.mean(stack, axis=0) >= 100).astype(np.uint8) * 255
        save_glyph(large_dir, ch, avg, (20, 32))
    print("Saved large digits:", sorted(large_collected.keys()))

    # 2. Мелкие цифры 0-9 из полей времени (без двоеточия!) и ВЫСТАВКА XXм
    small_sources = [
        ("p16_i01_x235_882x227.jpeg", (0.47, 0.03, 0.598, 0.185), ["1", "6", "3", "7"], True),
        ("p18_i00_x253_884x225.jpeg", (0.47, 0.03, 0.598, 0.185), ["1", "3", "4", "8"], True),
        ("p15_i01_x222_882x227.jpeg", (0.47, 0.03, 0.598, 0.185), ["1", "6", "2", "9"], True),
        ("p30_i01_x395_884x227.jpeg", (0.47, 0.03, 0.598, 0.185), ["1", "6", "5", "1"], True),
        ("p15_i00_x225_881x228.jpeg", (0.47, 0.03, 0.598, 0.185), ["1", "6", "3", "2"], True),
        ("p15_i01_x222_882x227.jpeg", (0.88, 0.03, 0.955, 0.185), ["0", "8"], False),
        ("p15_i02_x221_880x228.jpeg", (0.88, 0.03, 0.955, 0.185), ["0", "5"], False),
        ("p16_i00_x231_881x228.jpeg", (0.88, 0.03, 0.955, 0.185), ["0", "3"], False),
    ]
    small_collected: dict[str, list[np.ndarray]] = {}
    for fname, box, expected_digits, has_colon in small_sources:
        img = cv2.imread(str(IMG_DIR / fname))
        roi = crop_norm(img, *box)
        bin_roi = extract_green_binary(roi)
        chars = segment_chars(bin_roi, min_w=4, min_h=10, merge_gap=1)
        max_h = max((c[3] - c[1] for c in chars), default=0)
        # Отсекаем двоеточие (оно ниже цифр: < 85% высоты и узкое)
        digits = [
            c for c in chars
            if (c[3] - c[1]) >= int(max_h * 0.85) and (c[2] - c[0]) >= 6
        ]
        # Если в 5-элементном времени двоеточие всё-таки прошло, убираем средний (индекс 2)
        if has_colon and len(digits) == 5:
            digits.pop(2)
        print(f"Small {fname} {box}: found {len(digits)} vs {len(expected_digits)} widths={[c[2]-c[0] for c in digits]}")
        if len(digits) == len(expected_digits):
            for ch, (_, _, _, _, g) in zip(expected_digits, digits):
                small_collected.setdefault(ch, []).append(g)

    for ch, glyphs in sorted(small_collected.items()):
        stack = [cv2.resize(g, (14, 22), interpolation=cv2.INTER_AREA).astype(np.float32) for g in glyphs]
        avg = (np.mean(stack, axis=0) >= 100).astype(np.uint8) * 255
        save_glyph(small_dir, ch, avg, (14, 22))
    print("Saved small digits:", sorted(small_collected.keys()))

    # 3. Цельные шаблоны для состояний, режимов, БВК, предупреждений и Н/Д
    def save_region_tpl(folder: Path, label: str, fname: str, box: tuple[float, float, float, float], size: tuple[int, int]) -> None:
        img = cv2.imread(str(IMG_DIR / fname))
        roi = crop_norm(img, *box)
        bin_roi = extract_green_binary(roi)
        # Обрезаем по tight bbox активных пикселей
        ys, xs = np.where(bin_roi > 0)
        if len(xs) == 0:
            print(f"WARNING: empty region for {label} in {fname}")
            return
        tight = bin_roi[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
        resized = cv2.resize(tight, size, interpolation=cv2.INTER_AREA)
        _, resized = cv2.threshold(resized, 90, 255, cv2.THRESH_BINARY)
        cv2.imwrite(str(folder / f"{label}.png"), resized)

    save_region_tpl(states_dir, "ОЖИДАНИЕ", "p15_i00_x225_881x228.jpeg", (0.70, 0.03, 0.99, 0.195), (160, 28))
    save_region_tpl(states_dir, "НАВИГАЦИЯ", "p16_i01_x235_882x227.jpeg", (0.70, 0.03, 0.99, 0.195), (160, 28))
    save_region_tpl(states_dir, "ВЫСТАВКА", "p15_i01_x222_882x227.jpeg", (0.70, 0.03, 0.875, 0.195), (120, 28))

    save_region_tpl(modes_dir, "БИН+СНС", "p18_i00_x253_884x225.jpeg", (0.80, 0.80, 0.99, 0.97), (120, 26))
    save_region_tpl(modes_dir, "БИН", "p18_i01_x250_882x228.jpeg", (0.80, 0.80, 0.99, 0.97), (60, 26))
    save_region_tpl(modes_dir, "СНС", "p18_i02_x252_883x226.jpeg", (0.80, 0.80, 0.99, 0.97), (60, 26))

    save_region_tpl(flags_dir, "БВК", "p14_i00_x214_844x227.jpeg", (0.60, 0.03, 0.695, 0.195), (60, 26))
    save_region_tpl(flags_dir, "Н_Д", "p19_i03_x261_875x242.jpeg", (0.095, 0.25, 0.45, 0.48), (64, 32))

    save_region_tpl(warnings_dir, "EXCL", "p17_i00_x243_876x268.jpeg", (0.69, 0.80, 0.79, 0.97), (24, 26))
    save_region_tpl(warnings_dir, "C", "p17_i01_x238_883x228.jpeg", (0.69, 0.80, 0.79, 0.97), (24, 26))
    save_region_tpl(warnings_dir, "H", "p17_i02_x240_883x226.jpeg", (0.69, 0.80, 0.79, 0.97), (24, 26))

    # Шаблоны заголовков меню
    menu_samples = [
        ("Инд-я геогр. коорд.", "p16_i01_x235_882x227.jpeg"),
        ("Ввод географ. коорд", "p18_i00_x253_884x225.jpeg"),
        ("Ввод прямоуг. коорд", "p22_i00_x289_884x224.jpeg"),
        ("Выдача в БВК", "p14_i00_x214_844x227.jpeg"),
        ("Режим выставки", "p23_i02_x308_883x228.jpeg"),
        ("Гирокомпасир-е 8мин", "p23_i03_x298_868x223.jpeg"),
        ("Гирокомпасир-е 5мин", "p32_i05_x413_868x223.jpeg"),
        ("Гирокомпасир-е 3мин", "p41_i05_x537_861x223.jpeg"),
        ("Информ. о системе", "p17_i00_x243_876x268.jpeg"),
        ("Калибровка системы", "p18_i01_x250_882x228.jpeg"),
        ("Выбор типа коорд-т", "p19_i02_x262_887x227.jpeg"),
    ]
    menu_index = {}
    for idx, (label, fname) in enumerate(menu_samples):
        key = f"menu_{idx:02d}"
        save_region_tpl(menus_dir, key, fname, (0.01, 0.03, 0.465, 0.195), (240, 26))
        menu_index[key] = label

    (TPL_DIR / "menu_index.json").write_text(json.dumps(menu_index, indent=2, ensure_ascii=False))
    print("Template library built successfully in", TPL_DIR)


if __name__ == "__main__":
    main()
