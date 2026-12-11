"""Генератор реалистичных тестовых видео (1280x720, 25fps) и PNG-последовательностей ПУ-13."""
from pathlib import Path
import json
import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
IMG_DIR = ROOT / "data" / "pdf_images"
OUT_DIR = ROOT / "data" / "samples"

PANEL_PHOTO = IMG_DIR / "p11_i00_x91_845x343.jpeg"
SCREEN_BOX = (142, 75, 639, 194)  # окно дисплея внутри фото корпуса ПУ-13

SCREENS = {
    "idle": IMG_DIR / "p15_i00_x225_881x228.jpeg",          # ОЖИДАНИЕ, 00°00'00"00
    "gk_08": IMG_DIR / "p15_i01_x222_882x227.jpeg",         # ВЫСТАВКА 08м
    "gk_05": IMG_DIR / "p15_i02_x221_880x228.jpeg",         # ВЫСТАВКА 05м
    "gk_03": IMG_DIR / "p16_i00_x231_881x228.jpeg",         # ВЫСТАВКА 03м
    "nav": IMG_DIR / "p16_i01_x235_882x227.jpeg",           # НАВИГАЦИЯ, 57°59'55"00 / 056°16'04"00 / 012°17'43" / 0123.5
    "input_nd": IMG_DIR / "p19_i03_x261_875x242.jpeg",      # Ввод географ. коорд, Н/Д
    "input_vals": IMG_DIR / "p18_i00_x253_884x225.jpeg",    # Ввод географ. коорд, 57°59'55"00 / 123°56'09" / 0054.1
    "err_c": IMG_DIR / "p17_i01_x238_883x228.jpeg",         # Ошибка C
    "err_h": IMG_DIR / "p17_i02_x240_883x226.jpeg",         # Предупреждение H
    "mode_bin": IMG_DIR / "p18_i01_x250_882x228.jpeg",      # Режим БИН
    "mode_sns": IMG_DIR / "p18_i02_x252_883x226.jpeg",      # Режим СНС
    "bvk_on": IMG_DIR / "p14_i00_x214_844x227.jpeg",        # Выдача в БВК включена
}


def load_screen(key: str) -> np.ndarray:
    img = cv2.imread(str(SCREENS[key]))
    if img is None:
        raise FileNotFoundError(SCREENS[key])
    return img


def mutate_screen_flicker_digit(screen: np.ndarray) -> np.ndarray:
    """Симулирует пропадание/частичное погасание одного разряда в широте."""
    out = screen.copy()
    h, w = out.shape[:2]
    # Затираем 2-й разряд широты ('7' в 57°)
    out[int(0.26 * h):int(0.47 * h), int(0.145 * w):int(0.185 * w)] = (5, 10, 5)
    return out


def mutate_screen_missing_label(screen: np.ndarray) -> np.ndarray:
    """Симулирует пропадание подписи поля B:."""
    out = screen.copy()
    h, w = out.shape[:2]
    out[int(0.25 * h):int(0.48 * h), int(0.01 * w):int(0.08 * w)] = (5, 10, 5)
    return out


def mutate_screen_course_jump(screen: np.ndarray) -> np.ndarray:
    """Симулирует резкий перескок курса (подставляет курс 123°56'09" из input_vals)."""
    out = screen.copy()
    alt = cv2.resize(load_screen("input_vals"), (out.shape[1], out.shape[0]))
    h, w = out.shape[:2]
    out[int(0.25 * h):int(0.48 * h), int(0.67 * w):int(0.99 * w)] = alt[int(0.25 * h):int(0.48 * h), int(0.67 * w):int(0.99 * w)]
    return out


def compose_stand_frame(
    panel_bg: np.ndarray,
    screen_img: np.ndarray,
    angle_deg: float = 0.0,
    dx: int = 0,
    dy: int = 0,
    scale: float = 1.0,
    brightness: float = 1.0,
    glare: bool = False,
    scanlines: bool = False,
    highlight_btn: str | None = None,
) -> np.ndarray:
    """Встраивает экран ПУ-13 в фото пульта и рендерит кадр стенда 1280x720 с перспективой/поворотом."""
    panel = panel_bg.copy()
    x1, y1, x2, y2 = SCREEN_BOX
    sw, sh = x2 - x1, y2 - y1
    scr = cv2.resize(screen_img, (sw, sh), interpolation=cv2.INTER_AREA)
    # Небольшие чёрные поля внутри рамки дисплея
    panel[y1:y2, x1:x2] = scr

    if highlight_btn == "btn_on":
        cv2.rectangle(panel, (62, 152), (132, 190), (80, 255, 80), -1)
        cv2.addWeighted(panel, 0.35, panel_bg, 0.65, 0, panel)
        panel[y1:y2, x1:x2] = scr
    elif highlight_btn == "btn_enter":
        cv2.rectangle(panel, (630, 212), (702, 240), (140, 255, 160), 2)

    # Помещаем панель на фон испытательного стенда 1280x720
    canvas = np.full((720, 1280, 3), (44, 48, 52), dtype=np.uint8)
    # Лёгкая текстура стола
    cv2.line(canvas, (0, 620), (1280, 620), (60, 64, 68), 2)

    ph, pw = panel.shape[:2]
    target_w = int(980 * scale)
    target_h = int(target_w * ph / pw)
    panel_rs = cv2.resize(panel, (target_w, target_h), interpolation=cv2.INTER_AREA)

    cx, cy = 640 + dx, 360 + dy
    px1 = max(0, cx - target_w // 2)
    py1 = max(0, cy - target_h // 2)
    px2 = min(1280, px1 + target_w)
    py2 = min(720, py1 + target_h)
    canvas[py1:py2, px1:px2] = panel_rs[: py2 - py1, : px2 - px1]

    # Поворот ±15 град вокруг центра
    if abs(angle_deg) > 0.05:
        M = cv2.getRotationMatrix2D((640, 360), angle_deg, 1.0)
        canvas = cv2.warpAffine(canvas, M, (1280, 720), borderMode=cv2.BORDER_CONSTANT, borderValue=(40, 44, 48))

    # Полосы развёртки
    if scanlines:
        canvas[::3, :, :] = (canvas[::3, :, :].astype(np.float32) * 0.88).astype(np.uint8)

    # Изменение освещённости
    if abs(brightness - 1.0) > 0.01:
        canvas = np.clip(canvas.astype(np.float32) * brightness, 0, 255).astype(np.uint8)

    # Мягкий блик на стекле
    if glare:
        overlay = np.zeros_like(canvas, dtype=np.float32)
        cv2.ellipse(overlay, (560, 290), (140, 55), -20, 0, 360, (55, 60, 55), -1)
        overlay = cv2.GaussianBlur(overlay, (61, 61), 0)
        canvas = np.clip(canvas.astype(np.float32) + overlay, 0, 255).astype(np.uint8)

    return canvas


def write_cycle_video(
    mp4_path: Path,
    frames: list[np.ndarray],
    fps: int = 25,
    png_dir: Path | None = None,
) -> None:
    mp4_path.parent.mkdir(parents=True, exist_ok=True)
    # Используем H.264 (avc1) для высокого качества и совместимости с браузерами, при недоступности — mp4v
    writer = cv2.VideoWriter(str(mp4_path), cv2.VideoWriter_fourcc(*"avc1"), fps, (1280, 720))
    if not writer.isOpened():
        writer = cv2.VideoWriter(str(mp4_path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (1280, 720))
    if png_dir is not None:
        png_dir.mkdir(parents=True, exist_ok=True)
    for idx, frame in enumerate(frames):
        writer.write(frame)
        if png_dir is not None:
            ts_ms = int(idx * (1000 / fps))
            cv2.imwrite(str(png_dir / f"frame_{ts_ms:06d}ms.png"), frame)
    writer.release()


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    batch_dir = OUT_DIR / "batch"
    batch_dir.mkdir(parents=True, exist_ok=True)

    panel_bg = cv2.imread(str(PANEL_PHOTO))
    if panel_bg is None:
        raise FileNotFoundError(PANEL_PHOTO)

    fps = 25  # 25 к/с по ТЗ

    # 1. Штатный цикл ГК 8 минут (6 сек = 150 кадров, поворот плавно от -12° до +12°, блики и развёртка)
    nominal_plan = [
        ("idle", 30, {"state": "ОЖИДАНИЕ", "latitude": "00°00'00\"00", "longitude": "000°00'00\"00", "course": "000°00'00\"", "altitude": "0000.0", "mnsto_mode": "БИН+СНС", "warning": "", "bvk": "", "time": "16:32"}),
        ("gk_08", 30, {"state": "ВЫСТАВКА 08м", "latitude": "00°00'00\"00", "longitude": "000°00'00\"00", "course": "000°00'00\"", "altitude": "0000.0", "mnsto_mode": "БИН+СНС", "warning": "", "bvk": "", "time": "16:29"}),
        ("gk_05", 30, {"state": "ВЫСТАВКА 05м", "latitude": "00°00'00\"00", "longitude": "000°00'00\"00", "course": "000°00'00\"", "altitude": "0000.0", "mnsto_mode": "БИН+СНС", "warning": "", "bvk": "", "time": "16:32"}),
        ("gk_03", 25, {"state": "ВЫСТАВКА 03м", "latitude": "00°00'00\"00", "longitude": "000°00'00\"00", "course": "000°00'00\"", "altitude": "0000.0", "mnsto_mode": "БИН+СНС", "warning": "", "bvk": "", "time": "16:34"}),
        ("nav", 35, {"state": "НАВИГАЦИЯ", "latitude": "57°59'55\"00", "longitude": "056°16'04\"00", "course": "012°17'43\"", "altitude": "0123.5", "mnsto_mode": "БИН+СНС", "warning": "", "bvk": "", "time": "16:37"}),
    ]
    nominal_frames = []
    gt_records = []
    idx = 0
    for key, count, truth in nominal_plan:
        scr = load_screen(key)
        for _ in range(count):
            # Плавно меняем угол в пределах ±13 градусов и смещение
            angle = 13.0 * np.sin(idx / 24.0)
            dx = int(35 * np.cos(idx / 30.0))
            dy = int(20 * np.sin(idx / 20.0))
            bright = 0.92 + 0.14 * np.sin(idx / 18.0)
            frame = compose_stand_frame(
                panel_bg,
                scr,
                angle_deg=float(angle),
                dx=dx,
                dy=dy,
                brightness=float(bright),
                glare=(idx % 45 < 10),
                scanlines=(idx % 2 == 0),
                highlight_btn="btn_enter" if key == "gk_08" else "btn_on",
            )
            nominal_frames.append(frame)
            gt_records.append({"frame_idx": idx, "timestamp_ms": int(idx * 40), "screen_key": key, "angle": round(float(angle), 2), "truth": truth})
            idx += 1

    write_cycle_video(
        OUT_DIR / "cycle_nominal_8m.mp4",
        nominal_frames,
        fps=fps,
        png_dir=OUT_DIR / "cycle_nominal_8m_frames",
    )
    (OUT_DIR / "cycle_nominal_8m_gt.json").write_text(json.dumps(gt_records, indent=2, ensure_ascii=False))
    print("Generated cycle_nominal_8m.mp4 + PNG sequence (150 frames)")

    # 2. Цикл со срывом ГК (ОЖИДАНИЕ -> ВЫСТАВКА 08м -> ВЫСТАВКА 05м -> срыв обратно в ОЖИДАНИЕ)
    abort_frames = []
    for key, count in [("idle", 25), ("gk_08", 30), ("gk_05", 30), ("idle", 35)]:
        scr = load_screen(key)
        for j in range(count):
            abort_frames.append(compose_stand_frame(panel_bg, scr, angle_deg=-7.5 + 0.05 * j, dx=15, dy=-10))
    write_cycle_video(OUT_DIR / "cycle_fault_abort.mp4", abort_frames, fps=fps)
    print("Generated cycle_fault_abort.mp4 (120 frames)")

    # 3. Цикл с аномалиями (моргание разряда, резкий перескок курса, пропадание подписи B:, Н/Д)
    nav_scr = load_screen("nav")
    anom_frames = []
    anom_seq = [
        (load_screen("idle"), 20),
        (load_screen("gk_03"), 25),
        (nav_scr, 20),
        (mutate_screen_flicker_digit(nav_scr), 5),
        (nav_scr, 10),
        (mutate_screen_course_jump(nav_scr), 15),
        (mutate_screen_missing_label(nav_scr), 10),
        (load_screen("err_c"), 15),
    ]
    for scr, count in anom_seq:
        for _ in range(count):
            anom_frames.append(compose_stand_frame(panel_bg, scr, angle_deg=5.0, glare=True))
    write_cycle_video(OUT_DIR / "cycle_anomalies.mp4", anom_frames, fps=fps)
    print("Generated cycle_anomalies.mp4 (120 frames)")

    # 4. Цикл 3 минуты + Н/Д на старте + БВК
    c3_frames = []
    for key, count in [("input_nd", 20), ("idle", 20), ("gk_03", 30), ("nav", 30)]:
        scr = load_screen(key)
        for _ in range(count):
            c3_frames.append(compose_stand_frame(panel_bg, scr, angle_deg=-11.0, dx=-25, dy=15))
    write_cycle_video(OUT_DIR / "cycle_3m_nominal.mp4", c3_frames, fps=fps)
    print("Generated cycle_3m_nominal.mp4 (100 frames)")

    # 5. Ложная запись (пустой стол / шум / фигуры — без экрана ПУ-13)
    false_frames = []
    rng = np.random.default_rng(42)
    for k in range(50):
        img = np.full((720, 1280, 3), (185, 180, 175), dtype=np.uint8)
        # Симуляция стола, чашки, листа бумаги, имитация "лица" (овал бежевого цвета)
        cv2.rectangle(img, (100, 120), (500, 520), (235, 235, 230), -1)
        cv2.circle(img, (850 + (k % 10), 320), 110, (170, 195, 225), -1)
        cv2.circle(img, (815, 295), 14, (50, 50, 50), -1)
        cv2.circle(img, (885, 295), 14, (50, 50, 50), -1)
        noise = rng.integers(-6, 7, img.shape, dtype=np.int16)
        img = np.clip(img.astype(np.int16) + noise, 0, 255).astype(np.uint8)
        false_frames.append(img)
    write_cycle_video(OUT_DIR / "false_empty_desk.mp4", false_frames, fps=fps)
    print("Generated false_empty_desk.mp4 (50 frames)")

    # 6. Пакет из 6 файлов для теста пакетной обработки (включая 1 битый файл)
    import shutil
    shutil.copyfile(OUT_DIR / "cycle_nominal_8m.mp4", batch_dir / "01_nominal_8m.mp4")
    shutil.copyfile(OUT_DIR / "cycle_3m_nominal.mp4", batch_dir / "02_nominal_3m.mp4")
    shutil.copyfile(OUT_DIR / "cycle_fault_abort.mp4", batch_dir / "03_fault_abort.mp4")
    shutil.copyfile(OUT_DIR / "cycle_anomalies.mp4", batch_dir / "04_anomalies.mp4")
    shutil.copyfile(OUT_DIR / "false_empty_desk.mp4", batch_dir / "05_false_desk.mp4")
    (batch_dir / "06_corrupted_file.mp4").write_bytes(b"NOT_A_VALID_MP4_STREAM_CORRUPTED_HEADER")
    print("Generated batch pack of 6 files in", batch_dir)


if __name__ == "__main__":
    main()
