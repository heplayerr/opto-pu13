"""CLI-утилита для запуска цикла испытаний по видео, PNG-последовательности или потоку из терминала."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.config_loader import save_panel_config
from app.engine import CycleRunner, build_cycle_archive_zip, build_protocol_csv


def main() -> None:
    parser = argparse.ArgumentParser(description="ОптикПУ-13: CLI-запуск анализа цикла испытаний")
    parser.add_argument("--source", required=True, help="Путь к видео (.mp4/.avi/.mov), папке PNG или RTSP/камере")
    parser.add_argument("--source-type", default="video", choices=["video", "png_sequence", "stream"], help="Тип источника")
    parser.add_argument("--panel", default="pu13_default", help="ID конфигурации пульта или путь к JSON-файлу")
    parser.add_argument("--program", default="gk_8min_nominal", help="ID программы цикла (из configs/cycles)")
    parser.add_argument("--operator", default="engineer_cli", help="Идентификатор оператора")
    parser.add_argument("--shift", default="Смена 1", help="Смена")
    parser.add_argument("--out-csv", default="", help="Куда сохранить протокол CSV (UTF-8)")
    parser.add_argument("--out-zip", default="", help="Куда сохранить ZIP-архив цикла")
    args = parser.parse_args()

    panel_id = args.panel
    p_path = Path(args.panel)
    if p_path.exists() and p_path.suffix.lower() == ".json":
        cfg = json.loads(p_path.read_text(encoding="utf-8"))
        saved = save_panel_config(cfg)
        panel_id = saved["id"]

    runner = CycleRunner()
    res = runner.run_cycle(
        source_type=args.source_type,
        source_target=args.source,
        program_id=args.program,
        panel_config_id=panel_id,
        operator_id=args.operator,
        shift_name=args.shift,
    )

    print(f"Цикл:     {res['cycle_code']}")
    print(f"Вердикт:  {res['overall_verdict']} (ГК: {res['gyro_status']})")
    print(f"Скорость: {res['avg_frame_ms']} мс/кадр | Кадров: {res['frames_processed']}")
    for st in res["steps"]:
        print(f"  Шаг #{st['step_id']} [{st['verdict']}]: {st['verdict_details']}")
    if res["anomalies"]:
        print(f"Аномалии ({len(res['anomalies'])}):")
        for an in res["anomalies"]:
            print(f"  Кадр #{an['frame_idx']} [{an['anomaly_type']} / {an['field_id']}]: {an['description']}")

    if args.out_csv:
        Path(args.out_csv).write_bytes(build_protocol_csv(res))
        print(f"CSV сохранён: {args.out_csv}")
    if args.out_zip:
        Path(args.out_zip).write_bytes(build_cycle_archive_zip(res))
        print(f"ZIP-архив сохранён: {args.out_zip}")


if __name__ == "__main__":
    main()
