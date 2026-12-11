"""Автоматический набор тестов по критериям оценки кейса ПУ-13."""
import csv
import io
import sys
from pathlib import Path
import zipfile
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

from prepare_samples import ensure_derived_samples  # noqa: E402
from app.main import app  # noqa: E402

ensure_derived_samples()
client = TestClient(app)


def test_health_and_configs():
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    panels = client.get("/api/panels").json()
    assert any(p["id"] == "pu13_default" for p in panels)

    modes = client.get("/api/modes").json()
    assert "ОЖИДАНИЕ" in modes["states"]
    assert "НАВИГАЦИЯ" in modes["states"]


def test_nominal_cycle_video_png_stream_identical():
    r_vid = client.post(
        "/api/cycles/run",
        json={
            "source_type": "video",
            "source_target": "data/samples/cycle_nominal_8m.mp4",
            "program_id": "gk_8min_nominal",
            "panel_config_id": "pu13_default",
            "shift_name": "Смена 1",
            "frame_step": 3,
        },
    )
    assert r_vid.status_code == 200, r_vid.text
    vid = r_vid.json()
    assert vid["overall_verdict"] == "соответствует"
    assert vid["gyro_status"] == "успешно"
    assert vid["avg_frame_ms"] < 300.0
    assert len(vid["steps"]) == 4

    r_png = client.post(
        "/api/cycles/run",
        json={
            "source_type": "png_sequence",
            "source_target": "data/samples/cycle_nominal_8m_frames",
            "program_id": "gk_8min_nominal",
            "panel_config_id": "pu13_default",
            "shift_name": "Смена 1",
            "frame_step": 3,
        },
    )
    assert r_png.status_code == 200, r_png.text
    png = r_png.json()

    r_str = client.post(
        "/api/cycles/run",
        json={
            "source_type": "stream",
            "source_target": "emu:data/samples/cycle_nominal_8m.mp4",
            "program_id": "gk_8min_nominal",
            "panel_config_id": "pu13_default",
            "shift_name": "Смена 2",
            "frame_step": 3,
        },
    )
    assert r_str.status_code == 200, r_str.text
    stm = r_str.json()

    # Значения всех ключевых полей и вердикты должны совпасть между видео, PNG и потоком
    assert vid["overall_verdict"] == png["overall_verdict"] == stm["overall_verdict"]
    for s_v, s_p, s_s in zip(vid["steps"], png["steps"], stm["steps"]):
        assert s_v["verdict"] == s_p["verdict"] == s_s["verdict"]
        for fid in ("state", "latitude", "longitude", "course", "altitude", "mnsto_mode", "warning", "bvk"):
            assert s_v["actual"].get(fid) == s_p["actual"].get(fid) == s_s["actual"].get(fid), (
                f"Mismatch in step {s_v['step_id']} field {fid}: "
                f"vid={s_v['actual'].get(fid)} png={s_p['actual'].get(fid)} stream={s_s['actual'].get(fid)}"
            )

    # Проверка экспорта CSV и ZIP-архива
    code = vid["cycle_code"]
    csv_resp = client.get(f"/api/cycles/{code}/csv")
    assert csv_resp.status_code == 200
    rows = list(csv.reader(io.StringIO(csv_resp.content.decode("utf-8-sig")), delimiter=";"))
    assert len(rows) > 5
    # Ищем фактическое значение курса в CSV и сверяем с интерфейсом
    course_rows = [row for row in rows if len(row) > 10 and row[1] == "4" and row[8] == "course"]
    assert course_rows and course_rows[0][10] == vid["steps"][3]["actual"]["course"]

    zip_resp = client.get(f"/api/cycles/{code}/archive")
    assert zip_resp.status_code == 200
    with zipfile.ZipFile(io.BytesIO(zip_resp.content)) as zf:
        names = zf.namelist()
        assert any(n.endswith("protocol.csv") for n in names)
        assert any(n.endswith("panel_config.json") for n in names)
        assert any(n.endswith("program.json") for n in names)
        assert any("/evidence/" in n for n in names)


def test_false_recording_rejected():
    r = client.post(
        "/api/cycles/run",
        json={
            "source_type": "video",
            "source_target": "data/samples/false_empty_desk.mp4",
            "program_id": "gk_8min_nominal",
            "panel_config_id": "pu13_default",
            "frame_step": 3,
        },
    )
    assert r.status_code == 200
    data = r.json()
    assert data["overall_verdict"] == "индикатор не обнаружен"
    assert data["summary"]["detected_frames"] == 0


def test_strict_tolerance_mismatch_and_evidence():
    r = client.post(
        "/api/cycles/run",
        json={
            "source_type": "video",
            "source_target": "data/samples/cycle_nominal_8m.mp4",
            "program_id": "gk_strict_tolerance",
            "panel_config_id": "pu13_default",
            "shift_name": "Смена 2",
            "frame_step": 3,
        },
    )
    assert r.status_code == 200
    data = r.json()
    assert data["overall_verdict"] == "расхождение"
    step3 = data["steps"][-1]
    assert step3["verdict"] == "расхождение"
    assert step3["evidence_overlay_path"]
    # Кадр-доказательство реально доступен по URL
    ev = client.get(step3["evidence_overlay_path"])
    assert ev.status_code == 200


def test_fault_abort_and_anomalies():
    r_abort = client.post(
        "/api/cycles/run",
        json={
            "source_type": "video",
            "source_target": "data/samples/cycle_fault_abort.mp4",
            "program_id": "gk_8min_nominal",
            "frame_step": 3,
        },
    )
    assert r_abort.status_code == 200
    ab = r_abort.json()
    assert ab["gyro_status"] == "срыв ГК"
    assert any(a["anomaly_type"] == "gyro_abort" for a in ab["anomalies"])

    r_anom = client.post(
        "/api/cycles/run",
        json={
            "source_type": "video",
            "source_target": "data/samples/cycle_anomalies.mp4",
            "program_id": "gk_3min_nominal",
            "frame_step": 2,
        },
    )
    assert r_anom.status_code == 200
    an = r_anom.json()
    types = {a["anomaly_type"] for a in an["anomalies"]}
    assert "digit_flicker" in types, f"Expected digit_flicker in {types}"
    assert "value_jump" in types, f"Expected value_jump in {types}"
    assert "missing_label" in types, f"Expected missing_label in {types}"
    assert "warning_indicator" in types, f"Expected warning_indicator in {types}"


def test_batch_processing_fault_tolerance():
    r = client.post(
        "/api/batch/run-samples",
        json={"program_id": "gk_8min_nominal", "panel_config_id": "pu13_default", "shift_name": "Смена 3"},
    )
    assert r.status_code == 200
    b = r.json()
    assert b["total_files"] == 6
    assert b["completed_files"] == 5
    assert b["failed_files"] == 1
    assert b["status"] == "completed_with_errors"


def test_analytics_and_panel_config_edit():
    # Редактирование конфига через API без правки кода
    dup = client.post("/api/panels/pu13_default/duplicate", json={"new_id": "pu13_test_copy", "new_name": "ПУ-13 тест"})
    assert dup.status_code == 200
    cfg = dup.json()
    cfg["min_confidence"] = 0.7
    upd = client.put("/api/panels/pu13_test_copy", json=cfg)
    assert upd.status_code == 200

    prev = client.post(
        "/api/cv/preview",
        json={
            "source_type": "video",
            "source_target": "data/samples/cycle_nominal_8m.mp4",
            "panel_config_id": "pu13_test_copy",
            "frame_index": 130,
        },
    )
    assert prev.status_code == 200
    assert prev.json()["analysis"]["detected"] is True

    # Удалим временный тестовый конфиг, чтобы не захламлять configs/panels
    (ROOT / "configs" / "panels" / "pu13_test_copy.json").unlink(missing_ok=True)

    an = client.get("/api/analytics")
    assert an.status_code == 200
    ad = an.json()
    assert ad["kpis"]["total_cycles"] >= 5
    assert len(ad["fields_metrics"]) >= 8
    assert len(ad["shifts"]) >= 2
