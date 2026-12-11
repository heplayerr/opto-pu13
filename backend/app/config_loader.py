"""Загрузка и сохранение внешних JSON-конфигураций пульта, справочника режимов и программ циклов."""
from pathlib import Path
import json
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
CONFIGS_DIR = PROJECT_ROOT / "configs"
PANELS_DIR = CONFIGS_DIR / "panels"
CYCLES_DIR = CONFIGS_DIR / "cycles"
MODES_PATH = CONFIGS_DIR / "modes.json"
DATA_DIR = PROJECT_ROOT / "data"
TEMPLATES_DIR = DATA_DIR / "templates"
EVIDENCE_DIR = DATA_DIR / "evidence"
SAMPLES_DIR = DATA_DIR / "samples"
UPLOADS_DIR = DATA_DIR / "uploads"

for _d in (PANELS_DIR, CYCLES_DIR, EVIDENCE_DIR, UPLOADS_DIR):
    _d.mkdir(parents=True, exist_ok=True)


def load_modes() -> dict[str, Any]:
    return json.loads(MODES_PATH.read_text(encoding="utf-8"))


def list_panel_configs() -> list[dict[str, Any]]:
    items = []
    for p in sorted(PANELS_DIR.glob("*.json")):
        try:
            items.append(json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            continue
    return items


def load_panel_config(panel_id: str) -> dict[str, Any]:
    path = PANELS_DIR / f"{panel_id}.json"
    if not path.exists():
        raise FileNotFoundError(f"Конфигурация пульта '{panel_id}' не найдена")
    return json.loads(path.read_text(encoding="utf-8"))


def save_panel_config(config: dict[str, Any]) -> dict[str, Any]:
    panel_id = str(config.get("id", "")).strip()
    if not panel_id:
        raise ValueError("Поле 'id' конфигурации пульта обязательно")
    safe_id = "".join(c for c in panel_id if c.isalnum() or c in ("_", "-"))
    config["id"] = safe_id
    path = PANELS_DIR / f"{safe_id}.json"
    path.write_text(json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8")
    return config


def duplicate_panel_config(source_id: str, new_id: str, new_name: str | None = None) -> dict[str, Any]:
    cfg = load_panel_config(source_id)
    cfg["id"] = new_id
    cfg["name"] = new_name or f"{cfg.get('name', source_id)} (копия)"
    return save_panel_config(cfg)


def list_cycle_programs() -> list[dict[str, Any]]:
    items = []
    for p in sorted(CYCLES_DIR.glob("*.json")):
        try:
            items.append(json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            continue
    return items


def load_cycle_program(cycle_id: str) -> dict[str, Any]:
    path = CYCLES_DIR / f"{cycle_id}.json"
    if not path.exists():
        raise FileNotFoundError(f"Программа цикла '{cycle_id}' не найдена")
    return json.loads(path.read_text(encoding="utf-8"))


def save_cycle_program(program: dict[str, Any]) -> dict[str, Any]:
    cid = str(program.get("id", "")).strip()
    if not cid:
        raise ValueError("Поле 'id' программы цикла обязательно")
    safe_id = "".join(c for c in cid if c.isalnum() or c in ("_", "-"))
    program["id"] = safe_id
    path = CYCLES_DIR / f"{safe_id}.json"
    path.write_text(json.dumps(program, indent=2, ensure_ascii=False), encoding="utf-8")
    return program
