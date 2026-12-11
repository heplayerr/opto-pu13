"""Единый интерфейс источников видеоданных (файл видео, последовательность PNG, поток камеры)."""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Iterator
import numpy as np


@dataclass
class FramePacket:
    frame_idx: int
    timestamp_ms: int
    image: np.ndarray
    source_type: str  # "video" | "png_sequence" | "stream"
    source_name: str


class FrameSource(ABC):
    @abstractmethod
    def frames(self, step: int = 1, max_frames: int | None = None) -> Iterator[FramePacket]:
        """Генерирует кадры с таймстампами в едином формате."""

    @abstractmethod
    def close(self) -> None:
        """Освобождает ресурсы источника."""

    def __enter__(self) -> "FrameSource":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()
