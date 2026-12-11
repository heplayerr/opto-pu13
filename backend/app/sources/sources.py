"""Реализации источников кадров: видеофайл, последовательность PNG и живой/эмулированный поток."""
from pathlib import Path
import re
import time
from typing import Iterator
import cv2
import numpy as np

from .base import FramePacket, FrameSource


class VideoFileSource(FrameSource):
    """Приём и декодирование видеофайлов MP4/AVI/MOV."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        if not self.path.exists():
            raise FileNotFoundError(f"Видеофайл не найден: {self.path}")
        self.cap = cv2.VideoCapture(str(self.path))
        if not self.cap.isOpened():
            raise RuntimeError(f"Не удалось открыть видеофайл (повреждён или неподдерживаемый формат): {self.path.name}")
        fps = self.cap.get(cv2.CAP_PROP_FPS)
        self.fps = float(fps) if fps and fps > 0 else 25.0
        self.total_frames = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)

    def frames(self, step: int = 1, max_frames: int | None = None) -> Iterator[FramePacket]:
        idx = 0
        yielded = 0
        while True:
            ok, frame = self.cap.read()
            if not ok or frame is None:
                break
            if idx % max(1, step) == 0:
                ts_ms = int(round(idx * (1000.0 / self.fps)))
                yield FramePacket(
                    frame_idx=idx,
                    timestamp_ms=ts_ms,
                    image=frame,
                    source_type="video",
                    source_name=self.path.name,
                )
                yielded += 1
                if max_frames is not None and yielded >= max_frames:
                    break
            idx += 1

    def close(self) -> None:
        if self.cap is not None:
            self.cap.release()


def _extract_timestamp_ms(filename: str, fallback_idx: int, fps: float = 25.0) -> int:
    m = re.search(r"(\d+)\s*ms", filename, flags=re.IGNORECASE)
    if m:
        return int(m.group(1))
    nums = re.findall(r"\d+", filename)
    if nums:
        return int(nums[-1])
    return int(round(fallback_idx * (1000.0 / fps)))


class ImageSequenceSource(FrameSource):
    """Приём последовательности PNG/JPG-кадров с таймстампами в именах файлов."""

    def __init__(self, directory: str | Path, fps: float = 25.0) -> None:
        self.directory = Path(directory)
        if not self.directory.exists() or not self.directory.is_dir():
            raise FileNotFoundError(f"Директория кадров не найдена: {self.directory}")
        self.fps = fps
        files = [
            p for p in self.directory.iterdir()
            if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".bmp")
        ]
        if not files:
            raise RuntimeError(f"В папке нет изображений: {self.directory}")
        self.items = sorted(
            [(p, _extract_timestamp_ms(p.name, i, fps)) for i, p in enumerate(files)],
            key=lambda x: (x[1], x[0].name),
        )
        self.total_frames = len(self.items)

    def frames(self, step: int = 1, max_frames: int | None = None) -> Iterator[FramePacket]:
        yielded = 0
        for idx, (path, ts_ms) in enumerate(self.items):
            if idx % max(1, step) != 0:
                continue
            frame = cv2.imread(str(path))
            if frame is None:
                continue
            yield FramePacket(
                frame_idx=idx,
                timestamp_ms=ts_ms,
                image=frame,
                source_type="png_sequence",
                source_name=f"{self.directory.name}/{path.name}",
            )
            yielded += 1
            if max_frames is not None and yielded >= max_frames:
                break

    def close(self) -> None:
        pass


class StreamSource(FrameSource):
    """Приём живого потока (USB-камера по индексу, RTSP/HTTP URL, либо сетевой/файловый стрим)."""

    def __init__(self, target: str | int, emulate_realtime: bool = False) -> None:
        self.target = target
        self.emulate_realtime = emulate_realtime
        if isinstance(target, str) and target.isdigit():
            self.cap = cv2.VideoCapture(int(target))
            self.source_name = f"camera:{target}"
        elif isinstance(target, int):
            self.cap = cv2.VideoCapture(target)
            self.source_name = f"camera:{target}"
        else:
            self.cap = cv2.VideoCapture(str(target))
            self.source_name = str(target)

        if not self.cap.isOpened():
            raise RuntimeError(f"Не удалось подключиться к потоку: {target}")
        fps = self.cap.get(cv2.CAP_PROP_FPS)
        self.fps = float(fps) if fps and fps > 0 else 25.0

    def frames(self, step: int = 1, max_frames: int | None = None) -> Iterator[FramePacket]:
        idx = 0
        yielded = 0
        t0 = time.monotonic()
        while True:
            ok, frame = self.cap.read()
            if not ok or frame is None:
                break
            if idx % max(1, step) == 0:
                if self.emulate_realtime:
                    ts_ms = int(round(idx * (1000.0 / self.fps)))
                else:
                    ts_ms = int(round((time.monotonic() - t0) * 1000.0))
                yield FramePacket(
                    frame_idx=idx,
                    timestamp_ms=ts_ms,
                    image=frame,
                    source_type="stream",
                    source_name=self.source_name,
                )
                yielded += 1
                if max_frames is not None and yielded >= max_frames:
                    break
            idx += 1

    def close(self) -> None:
        if self.cap is not None:
            self.cap.release()


def open_source(source_type: str, target: str) -> FrameSource:
    if source_type == "video":
        return VideoFileSource(target)
    if source_type == "png_sequence":
        return ImageSequenceSource(target)
    if source_type == "stream":
        # Поддерживаем эмуляцию потока из видеофайла с префиксом "emu:" для отладки без физ. камеры
        if target.startswith("emu:"):
            return StreamSource(target[4:], emulate_realtime=True)
        return StreamSource(target)
    raise ValueError(f"Неизвестный тип источника: {source_type}")
