"""Адаптер команд управления ПУ-13 (стендовый/эмуляционный интерфейс отправки команд)."""
from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass
class CommandReceipt:
    command: str
    sent_at: str
    channel: str
    description: str
    acknowledged_visually: bool = False


COMMAND_DESCRIPTIONS = {
    "START_GYRO_8M": "Отправка команды запуска гирокомпасирования (8 мин) на ПУ-13",
    "START_GYRO_5M": "Отправка команды запуска гирокомпасирования (5 мин) на ПУ-13",
    "START_GYRO_3M": "Отправка команды запуска гирокомпасирования (3 мин) на ПУ-13",
    "READ_NAV_PARAMS": "Снятие навигационных параметров (B, L, Курс, H) с индикатора",
    "SWITCH_SUBMENU": "Переключение подменю ПУ-13 (прямоуг. координаты / углы ориентации / скорости)",
    "APPLY_CORRECTION": "Ввод и подтверждение коррекции навигационной системы",
}


class PanelCommandAdapter:
    """Абстракция канала управления пультом ПУ-13 (без привязки к физическому оборудованию)."""

    def __init__(self, channel: str = "virtual-stand-bus") -> None:
        self.channel = channel

    def send_command(self, command: str) -> CommandReceipt:
        return CommandReceipt(
            command=command,
            sent_at=datetime.now(timezone.utc).isoformat(),
            channel=self.channel,
            description=COMMAND_DESCRIPTIONS.get(command, f"Команда ПУ-13: {command}"),
        )
