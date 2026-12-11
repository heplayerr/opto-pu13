"""FastAPI + WebSocket сервер системы оптического контроля ПУ-13."""
import asyncio
import base64
from pathlib import Path
import shutil
from typing import Any
import uuid
import cv2
from fastapi import FastAPI, File, Form, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
import psutil
from pydantic import BaseModel

from .config_loader import (
    EVIDENCE_DIR,
    PROJECT_ROOT,
    SAMPLES_DIR,
    UPLOADS_DIR,
    duplicate_panel_config,
    list_cycle_programs,
    list_panel_configs,
    load_cycle_program,
    load_modes,
    load_panel_config,
    save_cycle_program,
    save_panel_config,
)
from .cv import FramePipeline, PU13Recognizer
from .database import get_cycle_detail, init_db, list_cycles
from .engine import (
    CycleRunner,
    build_cycle_archive_zip,
    build_protocol_csv,
    compute_analytics,
    list_batches,
    run_batch_processing,
)
from .sources import open_source

init_db()

app = FastAPI(title="ОптикПУ-13 API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static/evidence", StaticFiles(directory=str(EVIDENCE_DIR)), name="evidence")

PIPELINE = FramePipeline()
RUNNER = CycleRunner(PIPELINE)


def _encode_jpg_b64(img, quality: int = 82) -> str:
    ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        return ""
    return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode("ascii")


def _resolve_source_path(source_type: str, target: str) -> str:
    if source_type == "stream":
        if target.startswith("emu:"):
            raw_t = target[4:]
            p = Path(raw_t)
            if not p.is_absolute():
                p = (PROJECT_ROOT / raw_t).resolve()
            return "emu:" + str(p)
        return target
    p = Path(target)
    if not p.is_absolute():
        p = (PROJECT_ROOT / target).resolve()
    return str(p)


class RunCycleRequest(BaseModel):
    source_type: str = "video"  # video | png_sequence | stream
    source_target: str
    program_id: str = "gk_8min_nominal"
    panel_config_id: str = "pu13_default"
    operator_id: str = "engineer_01"
    shift_name: str = "Смена 1"
    start_step_id: int = 1
    frame_step: int = 2
    existing_cycle_code: str | None = None
    rerun_step_id: int | None = None


class PreviewRequest(BaseModel):
    source_type: str = "video"
    source_target: str
    panel_config_id: str = "pu13_default"
    panel_config_override: dict[str, Any] | None = None
    frame_index: int = 125


class DuplicatePanelRequest(BaseModel):
    new_id: str
    new_name: str | None = None


class BatchSamplesRequest(BaseModel):
    program_id: str = "gk_8min_nominal"
    panel_config_id: str = "pu13_default"
    operator_id: str = "engineer_01"
    shift_name: str = "Смена 1"


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "algorithm_version": PU13Recognizer.ALGORITHM_VERSION,
        "cpu_percent": psutil.cpu_percent(interval=None),
        "memory_percent": psutil.virtual_memory().percent,
    }


@app.get("/api/modes")
def api_modes() -> dict[str, Any]:
    return load_modes()


@app.get("/api/sources/samples")
def api_list_samples() -> dict[str, Any]:
    videos = []
    png_dirs = []
    if SAMPLES_DIR.exists():
        for p in sorted(SAMPLES_DIR.iterdir()):
            if p.is_file() and p.suffix.lower() in (".mp4", ".avi", ".mov"):
                videos.append({"name": p.name, "path": str(p.relative_to(PROJECT_ROOT)), "type": "video"})
            elif p.is_dir() and p.name != "batch":
                cnt = len(list(p.glob("*.png")))
                if cnt > 0:
                    png_dirs.append({"name": f"{p.name} ({cnt} PNG)", "path": str(p.relative_to(PROJECT_ROOT)), "type": "png_sequence"})

    uploads = []
    if UPLOADS_DIR.exists():
        for p in sorted(UPLOADS_DIR.iterdir()):
            if p.is_file() and p.suffix.lower() in (".mp4", ".avi", ".mov"):
                uploads.append({"name": f"[Загружено] {p.name}", "path": str(p.relative_to(PROJECT_ROOT)), "type": "video"})
            elif p.is_dir():
                cnt = len(list(p.glob("*.png")))
                if cnt > 0:
                    uploads.append({"name": f"[Загружено] {p.name} ({cnt} PNG)", "path": str(p.relative_to(PROJECT_ROOT)), "type": "png_sequence"})

    streams = [
        {"name": "Поток-эмулятор: Штатный ГК 8 мин", "path": "emu:data/samples/cycle_nominal_8m.mp4", "type": "stream"},
        {"name": "Поток-эмулятор: Аномалии и сбои", "path": "emu:data/samples/cycle_anomalies.mp4", "type": "stream"},
        {"name": "USB-камера #0 (в реальном времени)", "path": "0", "type": "stream"},
    ]

    batch_dir = SAMPLES_DIR / "batch"
    batch_files = [p.name for p in sorted(batch_dir.iterdir()) if p.is_file()] if batch_dir.exists() else []
    return {
        "videos": videos + uploads,
        "png_sequences": png_dirs,
        "streams": streams,
        "batch_sample_files": batch_files,
    }


@app.post("/api/sources/upload")
async def api_upload_source(files: list[UploadFile] = File(...)) -> dict[str, Any]:
    if not files:
        raise HTTPException(400, "Файлы не переданы")

    # Если загружен один видеофайл
    if len(files) == 1 and Path(files[0].filename or "").suffix.lower() in (".mp4", ".avi", ".mov"):
        f = files[0]
        safe_name = f"{uuid.uuid4().hex[:6]}_{Path(f.filename).name}"
        dest = UPLOADS_DIR / safe_name
        dest.write_bytes(await f.read())
        return {
            "source_type": "video",
            "source_target": str(dest.relative_to(PROJECT_ROOT)),
            "name": safe_name,
        }

    # Если загружена последовательность PNG-кадров
    seq_dir = UPLOADS_DIR / f"seq_{uuid.uuid4().hex[:6]}"
    seq_dir.mkdir(parents=True, exist_ok=True)
    saved = 0
    for f in files:
        fname = Path(f.filename or f"frame_{saved:05d}.png").name
        if Path(fname).suffix.lower() in (".png", ".jpg", ".jpeg"):
            (seq_dir / fname).write_bytes(await f.read())
            saved += 1
    if saved == 0:
        shutil.rmtree(seq_dir, ignore_errors=True)
        raise HTTPException(400, "Поддерживаются видео (.mp4/.avi/.mov) или кадры (.png/.jpg)")
    return {
        "source_type": "png_sequence",
        "source_target": str(seq_dir.relative_to(PROJECT_ROOT)),
        "name": f"{seq_dir.name} ({saved} кадров)",
    }


# --- Конфигурации пульта (ROI) ---
@app.get("/api/panels")
def api_list_panels() -> list[dict[str, Any]]:
    return list_panel_configs()


@app.get("/api/panels/{panel_id}")
def api_get_panel(panel_id: str) -> dict[str, Any]:
    try:
        return load_panel_config(panel_id)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc))


@app.put("/api/panels/{panel_id}")
def api_update_panel(panel_id: str, config: dict[str, Any]) -> dict[str, Any]:
    config["id"] = panel_id
    return save_panel_config(config)


@app.post("/api/panels")
def api_create_panel(config: dict[str, Any]) -> dict[str, Any]:
    try:
        return save_panel_config(config)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/panels/{panel_id}/duplicate")
def api_duplicate_panel(panel_id: str, req: DuplicatePanelRequest) -> dict[str, Any]:
    try:
        return duplicate_panel_config(panel_id, req.new_id, req.new_name)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(400, str(exc))


# --- Программы циклов ---
@app.get("/api/cycles/programs")
def api_list_programs() -> list[dict[str, Any]]:
    return list_cycle_programs()


@app.post("/api/cycles/programs")
def api_save_program(program: dict[str, Any]) -> dict[str, Any]:
    try:
        return save_cycle_program(program)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


# --- Превью кадра и live-проверка редактирования ROI ---
@app.post("/api/cv/preview")
def api_cv_preview(req: PreviewRequest) -> dict[str, Any]:
    panel_cfg = req.panel_config_override or load_panel_config(req.panel_config_id)
    resolved = _resolve_source_path(req.source_type, req.source_target)
    try:
        with open_source(req.source_type, resolved) as src:
            chosen = None
            for pkt in src.frames(step=1):
                chosen = pkt
                if pkt.frame_idx >= req.frame_index:
                    break
            if chosen is None:
                raise HTTPException(400, "Источник не содержит кадров")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(400, str(exc))

    analysis = PIPELINE.process(chosen.image, panel_cfg, chosen.frame_idx, chosen.timestamp_ms)
    overlay = PIPELINE.render_overlay(analysis, panel_cfg, chosen.image)
    warped_b64 = _encode_jpg_b64(analysis.warped_bgr, quality=92) if analysis.warped_bgr is not None else ""
    return {
        "analysis": analysis.to_dict(),
        "warped_image": warped_b64,
        "overlay_image": _encode_jpg_b64(overlay, quality=90),
        "raw_image": _encode_jpg_b64(chosen.image, quality=78),
    }


# --- Проведение циклов испытаний ---
@app.post("/api/cycles/run")
def api_run_cycle(req: RunCycleRequest) -> dict[str, Any]:
    resolved = _resolve_source_path(req.source_type, req.source_target)
    try:
        return RUNNER.run_cycle(
            source_type=req.source_type,
            source_target=resolved,
            program_id=req.program_id,
            panel_config_id=req.panel_config_id,
            operator_id=req.operator_id,
            shift_name=req.shift_name,
            start_step_id=req.start_step_id,
            frame_step=req.frame_step,
            existing_cycle_code=req.existing_cycle_code,
            rerun_step_id=req.rerun_step_id,
        )
    except Exception as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/cycles")
def api_list_cycles(limit: int = 100) -> list[dict[str, Any]]:
    return list_cycles(limit=limit)


@app.get("/api/cycles/{cycle_code}")
def api_get_cycle(cycle_code: str) -> dict[str, Any]:
    detail = get_cycle_detail(cycle_code)
    if detail is None:
        raise HTTPException(404, f"Цикл '{cycle_code}' не найден")
    return detail


@app.get("/api/cycles/{cycle_code}/csv")
def api_export_csv(cycle_code: str) -> Response:
    detail = get_cycle_detail(cycle_code)
    if detail is None:
        raise HTTPException(404, f"Цикл '{cycle_code}' не найден")
    csv_bytes = build_protocol_csv(detail)
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{cycle_code}_protocol.csv"'},
    )


@app.get("/api/cycles/{cycle_code}/archive")
def api_export_archive(cycle_code: str) -> Response:
    detail = get_cycle_detail(cycle_code)
    if detail is None:
        raise HTTPException(404, f"Цикл '{cycle_code}' не найден")
    zip_bytes = build_cycle_archive_zip(detail)
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{cycle_code}_archive.zip"'},
    )


# --- Пакетная обработка (до 20 видео) ---
@app.post("/api/batch/run-samples")
def api_batch_run_samples(req: BatchSamplesRequest) -> dict[str, Any]:
    batch_dir = SAMPLES_DIR / "batch"
    if not batch_dir.exists():
        raise HTTPException(404, "Тестовый пакет видео не найден")
    files = [(p.name, str(p)) for p in sorted(batch_dir.iterdir()) if p.is_file()]
    return run_batch_processing(
        files=files,
        program_id=req.program_id,
        panel_config_id=req.panel_config_id,
        operator_id=req.operator_id,
        shift_name=req.shift_name,
        runner=RUNNER,
    )


@app.post("/api/batch/upload")
async def api_batch_upload(
    files: list[UploadFile] = File(...),
    program_id: str = Form("gk_8min_nominal"),
    panel_config_id: str = Form("pu13_default"),
    operator_id: str = Form("engineer_01"),
    shift_name: str = Form("Смена 1"),
) -> dict[str, Any]:
    if not files:
        raise HTTPException(400, "Файлы не выбраны")
    if len(files) > 20:
        raise HTTPException(400, "Максимум 20 видеозаписей за одну загрузку")
    job_dir = UPLOADS_DIR / f"batch_{uuid.uuid4().hex[:6]}"
    job_dir.mkdir(parents=True, exist_ok=True)
    pairs: list[tuple[str, str]] = []
    for f in files:
        fname = Path(f.filename or f"video_{len(pairs)}.mp4").name
        dest = job_dir / fname
        dest.write_bytes(await f.read())
        pairs.append((fname, str(dest)))
    return run_batch_processing(
        files=pairs,
        program_id=program_id,
        panel_config_id=panel_config_id,
        operator_id=operator_id,
        shift_name=shift_name,
        runner=RUNNER,
    )


@app.get("/api/batch")
def api_list_batches() -> list[dict[str, Any]]:
    return list_batches()


# --- Аналитика для Руководителя ---
@app.get("/api/analytics")
def api_analytics() -> dict[str, Any]:
    return compute_analytics()


# --- WebSocket: лайв-мониторинг видео/потока с наложенными ROI ---
@app.websocket("/ws/live")
async def ws_live(websocket: WebSocket) -> None:
    await websocket.accept()
    try:
        init_msg = await websocket.receive_json()
        source_type = init_msg.get("source_type", "video")
        source_target = _resolve_source_path(source_type, init_msg.get("source_target", ""))
        panel_cfg = load_panel_config(init_msg.get("panel_config_id", "pu13_default"))
        program_id = init_msg.get("program_id", "gk_8min_nominal")
        frame_step = int(init_msg.get("frame_step", 3))
        delay_ms = int(init_msg.get("delay_ms", 45))

        def _open():
            return open_source(source_type, source_target)

        src = await asyncio.to_thread(_open)
        try:
            it = iter(src.frames(step=max(1, frame_step)))
            while True:
                pkt = await asyncio.to_thread(lambda: next(it, None))
                if pkt is None:
                    break
                # Выносим тяжёлую CV-обработку в поток, чтобы не блокировать WebSocket ping/pong
                def _proc(frame_pkt=pkt):
                    an = PIPELINE.process(frame_pkt.image, panel_cfg, frame_pkt.frame_idx, frame_pkt.timestamp_ms)
                    ov = PIPELINE.render_overlay(an, panel_cfg, frame_pkt.image)
                    return an.to_dict(), _encode_jpg_b64(ov, quality=82), _encode_jpg_b64(frame_pkt.image, quality=62)

                an_dict, ov_b64, raw_b64 = await asyncio.to_thread(_proc)
                await websocket.send_json(
                    {
                        "type": "frame",
                        "analysis": an_dict,
                        "overlay_image": ov_b64,
                        "raw_image": raw_b64,
                    }
                )
                await asyncio.sleep(max(0.01, delay_ms / 1000.0))
        finally:
            await asyncio.to_thread(src.close)

        # Финализация и сохранение протокола в отдельном потоке (не вешает event loop)
        if init_msg.get("save_cycle", True):
            detail = await asyncio.to_thread(
                RUNNER.run_cycle,
                source_type=source_type,
                source_target=source_target,
                program_id=program_id,
                panel_config_id=panel_cfg["id"],
                operator_id=init_msg.get("operator_id", "engineer_01"),
                shift_name=init_msg.get("shift_name", "Смена 1"),
                start_step_id=int(init_msg.get("start_step_id", 1)),
                frame_step=max(1, frame_step),
            )
            await websocket.send_json({"type": "completed", "cycle": detail})
        else:
            await websocket.send_json({"type": "eof"})
        await websocket.close(code=1000)
    except WebSocketDisconnect:
        return
    except Exception as exc:
        try:
            await websocket.send_json({"type": "error", "message": str(exc)})
            await websocket.close(code=1011)
        except Exception:
            pass


# --- Раздача собранного фронтенда (если существует frontend/dist) ---
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"
if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        if full_path.startswith("api/") or full_path.startswith("ws/") or full_path.startswith("static/"):
            raise HTTPException(404)
        candidate = FRONTEND_DIST / full_path
        if candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(FRONTEND_DIST / "index.html"))
