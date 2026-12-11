"""Бенчмарк CV-ядра: точность по полям, режимы, ложные кадры, совпадение видео/PNG/потока и скорость (мс/кадр)."""
import sys
from pathlib import Path
import json
import psutil

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.config_loader import load_panel_config, SAMPLES_DIR
from app.sources import open_source
from app.cv import FramePipeline


def main() -> None:
    panel_cfg = load_panel_config("pu13_default")
    pipeline = FramePipeline()

    # 1. Тест на эталонном цикле (150 кадров с поворотом до ±13°, бликами и полосами развёртки)
    gt = json.loads((SAMPLES_DIR / "cycle_nominal_8m_gt.json").read_text(encoding="utf-8"))
    gt_map = {item["frame_idx"]: item["truth"] for item in gt}

    field_names = ["state", "time", "bvk", "latitude", "longitude", "course", "altitude", "warning", "mnsto_mode"]
    correct = {k: 0 for k in field_names}
    total = {k: 0 for k in field_names}
    timings = []
    video_readings = {}
    errors_sample = []

    with open_source("video", str(SAMPLES_DIR / "cycle_nominal_8m.mp4")) as src:
        for pkt in src.frames(step=3):
            res = pipeline.process(pkt.image, panel_cfg, pkt.frame_idx, pkt.timestamp_ms)
            timings.append(res.timings_ms["total_ms"])
            truth = gt_map[pkt.frame_idx]
            video_readings[pkt.frame_idx] = {k: (res.fields[k].value if k in res.fields else None) for k in field_names}
            for k in field_names:
                total[k] += 1
                got = res.fields[k].value if (res.detected and k in res.fields) else "<NOT_DETECTED>"
                if got == truth[k]:
                    correct[k] += 1
                elif len(errors_sample) < 15:
                    errors_sample.append((pkt.frame_idx, k, truth[k], got, res.fields[k].confidence if k in res.fields else 0.0))

    print("=== 1. ТОЧНОСТЬ НА ЭТАЛОННОМ ЦИКЛЕ (поворот ±13°, блики, развёртка) ===")
    overall_c = sum(correct.values())
    overall_t = sum(total.values())
    for k in field_names:
        acc = correct[k] / max(1, total[k]) * 100.0
        print(f"  {k:12s}: {correct[k]:3d}/{total[k]:3d} ({acc:6.2f}%)")
    print(f"  ОБЩАЯ ТОЧНОСТЬ: {overall_c}/{overall_t} ({overall_c / max(1, overall_t) * 100.0:.2f}%)")
    if errors_sample:
        print("  Примеры расхождений:")
        for e in errors_sample[:10]:
            print("   ", e)

    # 2. Сверка: видео vs PNG-последовательность vs эмулированный поток (должны совпасть!)
    png_matches = 0
    png_total = 0
    with open_source("png_sequence", str(SAMPLES_DIR / "cycle_nominal_8m_frames")) as src:
        for pkt in src.frames(step=3):
            res = pipeline.process(pkt.image, panel_cfg, pkt.frame_idx, pkt.timestamp_ms)
            got = {k: (res.fields[k].value if k in res.fields else None) for k in field_names}
            for k in field_names:
                png_total += 1
                if got[k] == video_readings[pkt.frame_idx][k]:
                    png_matches += 1

    stream_matches = 0
    stream_total = 0
    with open_source("stream", "emu:" + str(SAMPLES_DIR / "cycle_nominal_8m.mp4")) as src:
        for pkt in src.frames(step=3):
            res = pipeline.process(pkt.image, panel_cfg, pkt.frame_idx, pkt.timestamp_ms)
            got = {k: (res.fields[k].value if k in res.fields else None) for k in field_names}
            for k in field_names:
                stream_total += 1
                if got[k] == video_readings[pkt.frame_idx][k]:
                    stream_matches += 1

    print(f"\n=== 2. СОГЛАСОВАННОСТЬ ИСТОЧНИКОВ ===")
    print(f"  Видео vs PNG-последовательность: {png_matches}/{png_total} ({png_matches / max(1, png_total) * 100:.2f}%)")
    print(f"  Видео vs Поток (stream):         {stream_matches}/{stream_total} ({stream_matches / max(1, stream_total) * 100:.2f}%)")

    # 3. Ложные кадры (пустой стол / лицо / шум)
    false_pos = 0
    false_total = 0
    with open_source("video", str(SAMPLES_DIR / "false_empty_desk.mp4")) as src:
        for pkt in src.frames(step=2):
            res = pipeline.process(pkt.image, panel_cfg, pkt.frame_idx, pkt.timestamp_ms)
            false_total += 1
            if res.detected:
                false_pos += 1
    print(f"\n=== 3. ЛОЖНЫЕ КАДРЫ (false_empty_desk.mp4) ===")
    print(f"  Ложных срабатываний: {false_pos}/{false_total} (норма: 0)")

    # 4. Производительность
    avg_ms = sum(timings) / max(1, len(timings))
    max_ms = max(timings) if timings else 0.0
    cpu = psutil.cpu_percent(interval=0.1)
    print(f"\n=== 4. ПРОИЗВОДИТЕЛЬНОСТЬ (1280x720, CPU) ===")
    print(f"  Среднее время/кадр: {avg_ms:.2f} мс | Макс: {max_ms:.2f} мс (лимит ТЗ: <= 300 мс)")
    print(f"  CPU usage: {cpu:.1f}%")


if __name__ == "__main__":
    main()
