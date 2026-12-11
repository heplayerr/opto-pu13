"""Автоматическая подготовка папки PNG-кадров и пакетного набора из базовых MP4-файлов (без PDF)."""
from pathlib import Path
import shutil
import cv2

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "data" / "samples"


def ensure_derived_samples() -> None:
    nominal_mp4 = SAMPLES / "cycle_nominal_8m.mp4"
    png_dir = SAMPLES / "cycle_nominal_8m_frames"
    if nominal_mp4.exists() and (not png_dir.exists() or len(list(png_dir.glob("*.png"))) < 10):
        png_dir.mkdir(parents=True, exist_ok=True)
        cap = cv2.VideoCapture(str(nominal_mp4))
        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        idx = 0
        while True:
            ok, frame = cap.read()
            if not ok or frame is None:
                break
            ts_ms = int(round(idx * (1000.0 / fps)))
            cv2.imwrite(str(png_dir / f"frame_{ts_ms:06d}ms.png"), frame)
            idx += 1
        cap.release()
        print(f"Prepared {idx} PNG frames in {png_dir}")

    batch_dir = SAMPLES / "batch"
    if not batch_dir.exists() or len(list(batch_dir.iterdir())) < 6:
        batch_dir.mkdir(parents=True, exist_ok=True)
        mapping = [
            ("cycle_nominal_8m.mp4", "01_nominal_8m.mp4"),
            ("cycle_3m_nominal.mp4", "02_nominal_3m.mp4"),
            ("cycle_fault_abort.mp4", "03_fault_abort.mp4"),
            ("cycle_anomalies.mp4", "04_anomalies.mp4"),
            ("false_empty_desk.mp4", "05_false_desk.mp4"),
        ]
        for src_name, dst_name in mapping:
            src = SAMPLES / src_name
            dst = batch_dir / dst_name
            if src.exists() and not dst.exists():
                shutil.copyfile(src, dst)
        corrupted = batch_dir / "06_corrupted_file.mp4"
        if not corrupted.exists():
            corrupted.write_bytes(b"NOT_A_VALID_MP4_STREAM_CORRUPTED_HEADER")
        print(f"Prepared batch pack in {batch_dir}")


if __name__ == "__main__":
    ensure_derived_samples()
