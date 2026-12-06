"""End-to-end tests for FLORACARE AI Plant Doctor pipeline, quality gates, OOD, and APIs."""

import asyncio
import io
from pathlib import Path

import numpy as np
import pytest
import torch
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFilter
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from ai.inference.architecture import build_classifier_model
from ai.inference.explainer import build_plain_language_explanation
from ai.inference.predictor import PlantDiseasePredictor
from ai.inference.quality import assess_image_quality
from ai.training.split_dataset import create_leakage_free_splits
from ai.training.train import run_training_pipeline
from app.core.config import get_settings
from app.core.database import Base, get_db
from app.main import create_app
from app.services.plant_doctor_service import reset_predictor_cache


def _make_textured_leaf_image(
    *,
    bg_rgb=(245, 240, 230),
    leaf_rgb=(36, 118, 62),
    spot_rgb=None,
    size=(224, 224),
    seed=0,
) -> Image.Image:
    rng = np.random.default_rng(seed)
    arr = np.zeros((size[1], size[0], 3), dtype=np.uint8)
    arr[:, :] = bg_rgb
    noise = rng.integers(-8, 9, size=arr.shape)
    arr = np.clip(arr.astype(np.int16) + noise, 0, 255).astype(np.uint8)
    img = Image.fromarray(arr, mode="RGB")

    draw = ImageDraw.Draw(img)
    draw.ellipse((42, 26, size[0] - 42, size[1] - 26), fill=leaf_rgb, outline=(20, 70, 35), width=3)
    draw.line((size[0] // 2, 34, size[0] // 2, size[1] - 34), fill=(180, 210, 175), width=2)
    for y in range(60, size[1] - 50, 28):
        draw.line((size[0] // 2, y, size[0] // 2 - 42, y - 16), fill=(165, 200, 160), width=1)
        draw.line((size[0] // 2, y, size[0] // 2 + 42, y - 16), fill=(165, 200, 160), width=1)

    if spot_rgb is not None:
        for cx, cy in ((90, 95), (132, 128), (105, 152)):
            draw.ellipse((cx - 12, cy - 12, cx + 12, cy + 12), fill=spot_rgb, outline=(60, 30, 15), width=2)

    return img


def _image_to_png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def doctor_env(tmp_path, monkeypatch):
    """Provide isolated DB, upload dir, and configurable AI checkpoint paths."""
    db_file = tmp_path / "test_doctor.db"
    diag_dir = tmp_path / "diagnoses"
    plant_dir = tmp_path / "plants"
    diag_dir.mkdir(parents=True, exist_ok=True)
    plant_dir.mkdir(parents=True, exist_ok=True)

    test_engine = create_async_engine(
        f"sqlite+aiosqlite:///{db_file.as_posix()}",
        future=True,
    )
    TestingSessionLocal = async_sessionmaker(
        bind=test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    async def _create_tables():
        async with test_engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_tables())

    settings = get_settings()
    missing_weights = tmp_path / "missing" / "plant_disease_model.pt"
    missing_classes = tmp_path / "missing" / "class_indices.json"

    monkeypatch.setattr(type(settings), "diagnosis_upload_dir", property(lambda _self: diag_dir))
    monkeypatch.setattr(type(settings), "plant_upload_dir", property(lambda _self: plant_dir))
    monkeypatch.setattr(settings, "ai_model_path", str(missing_weights))
    monkeypatch.setattr(settings, "ai_class_map_path", str(missing_classes))
    reset_predictor_cache()

    test_app = create_app()

    async def _override_get_db():
        async with TestingSessionLocal() as session:
            yield session

    test_app.dependency_overrides[get_db] = _override_get_db

    yield test_app, settings, tmp_path, diag_dir

    reset_predictor_cache()
    asyncio.run(test_engine.dispose())


def _csrf_headers(client: TestClient) -> dict[str, str]:
    res = client.get("/api/v1/auth/csrf")
    assert res.status_code == 200
    return {"X-CSRF-Token": res.json()["csrf_token"]}


def _register_user(client: TestClient, name: str, email: str) -> None:
    res = client.post(
        "/api/v1/auth/register",
        headers=_csrf_headers(client),
        json={
            "full_name": name,
            "email": email,
            "password": "FloraUser2026!",
            "confirm_password": "FloraUser2026!",
            "terms_accepted": True,
        },
    )
    assert res.status_code == 201


def test_image_quality_gates_blur_dark_lowres_and_suitable():
    good_leaf = _make_textured_leaf_image()
    good_q = assess_image_quality(good_leaf)
    assert good_q.is_suitable is True
    assert good_q.issues == []

    # Blurry image
    blurry = good_leaf.filter(ImageFilter.GaussianBlur(radius=9))
    blur_q = assess_image_quality(blurry)
    assert blur_q.is_suitable is False
    assert "blurry" in blur_q.issues

    # Dark / blank image
    dark = Image.new("RGB", (256, 256), color=(5, 5, 5))
    dark_q = assess_image_quality(dark)
    assert dark_q.is_suitable is False
    assert "too_dark" in dark_q.issues or "flat_or_blank" in dark_q.issues

    # Low resolution image
    tiny = good_leaf.resize((64, 64))
    tiny_q = assess_image_quality(tiny)
    assert tiny_q.is_suitable is False
    assert "low_resolution" in tiny_q.issues


def test_backbones_and_leakage_free_splitting(tmp_path):
    # Verify both MobileNetV3 and EfficientNet-B0 architectures build cleanly
    for backbone in ("mobilenet_v3_large", "mobilenet_v3_small", "efficientnet_b0"):
        model = build_classifier_model(backbone, num_classes=3, pretrained=False)
        out = model(torch.randn(2, 3, 224, 224))
        assert out.shape == (2, 3)

    # Verify duplicate augmented leaf copies stay in the same split
    ds_dir = tmp_path / "pv_dup"
    for cls_idx, cls_name in enumerate(("Apple___Apple_scab", "Tomato___healthy")):
        cdir = ds_dir / cls_name
        cdir.mkdir(parents=True, exist_ok=True)
        for sample_idx in range(6):
            img = _make_textured_leaf_image(
                spot_rgb=(120, 75, 40) if cls_idx == 0 else None,
                seed=cls_idx * 100 + sample_idx,
            )
            img.save(cdir / f"leaf_{sample_idx}.png")
            if sample_idx == 0:
                # Near-duplicate augmented copy of leaf_0
                img.save(cdir / f"leaf_{sample_idx}_flip.png")

    manifest = create_leakage_free_splits(ds_dir, seed=42, use_dhash=True)
    train_groups = {s["group_key"] for s in manifest["splits"]["train"]}
    val_groups = {s["group_key"] for s in manifest["splits"]["val"]}
    test_groups = {s["group_key"] for s in manifest["splits"]["test"]}
    assert train_groups.isdisjoint(val_groups)
    assert train_groups.isdisjoint(test_groups)
    assert val_groups.isdisjoint(test_groups)


def test_training_calibration_evaluation_ood_and_explainer_guardrail(tmp_path):
    ds_dir = tmp_path / "plantvillage_mini"
    rw_dir = tmp_path / "real_world_mini"
    ckpt_dir = tmp_path / "checkpoints"

    classes = {
        "Apple___Apple_scab": (95, 70, 35),
        "Tomato___Early_blight": (155, 85, 25),
        "Tomato___healthy": None,
    }

    for cls_idx, (cls_name, spot_color) in enumerate(classes.items()):
        (ds_dir / cls_name).mkdir(parents=True, exist_ok=True)
        (rw_dir / cls_name).mkdir(parents=True, exist_ok=True)
        for i in range(8):
            img = _make_textured_leaf_image(
                leaf_rgb=(30 + cls_idx * 12, 115 - cls_idx * 10, 58),
                spot_rgb=spot_color,
                seed=cls_idx * 100 + i,
            )
            img.save(ds_dir / cls_name / f"sample_{i}.png")
        rw_img = _make_textured_leaf_image(spot_rgb=spot_color, seed=900 + cls_idx)
        rw_img.save(rw_dir / cls_name / "phone_0.png")

    report = run_training_pipeline(
        ds_dir,
        ckpt_dir,
        real_world_val_dir=rw_dir,
        backbone="mobilenet_v3_small",
        pretrained=False,
        batch_size=4,
        warmup_epochs=1,
        finetune_epochs=1,
        confidence_threshold=0.45,
        entropy_threshold=0.95,
        margin_threshold=0.05,
        use_dhash=False,
    )

    assert (ckpt_dir / "plant_disease_model.pt").is_file()
    assert (ckpt_dir / "class_indices.json").is_file()
    assert (ckpt_dir / "model_metadata.json").is_file()
    assert (ckpt_dir / "evaluation_report.json").is_file()
    assert "macro_precision" in report["test_metrics"]
    assert "macro_recall" in report["test_metrics"]
    assert "macro_f1" in report["test_metrics"]
    assert "confusion_matrix" in report["test_metrics"]
    assert report["real_world_metrics"]["num_samples"] == 3

    predictor = PlantDiseasePredictor(
        weights_path=ckpt_dir / "plant_disease_model.pt",
        class_map_path=ckpt_dir / "class_indices.json",
    )
    assert predictor.is_ready is True

    # Test uncertainty / OOD abstention when confidence threshold cannot be satisfied
    predictor.confidence_threshold = 0.9999
    uncertain_res = predictor.predict_pil(_make_textured_leaf_image(seed=777))
    assert uncertain_res["outcome_status"] == "uncertain"
    assert uncertain_res["predicted_label"] is None
    assert "Uncertain" in uncertain_res["most_likely_problem"]

    # Explainer strictly respects uncertain outcome and never invents a disease
    exp = build_plain_language_explanation(
        outcome_status="uncertain",
        predicted_label="Tomato___Late_blight",
        calibrated_confidence=0.4,
        alternatives=[],
        uncertainty_reasons=["Low confidence"],
        quality_feedback=[],
    )
    assert exp["disease_category"] == "uncertain"
    assert exp["identified_plant"] is None


def test_plant_doctor_api_persistence_quality_and_isolation(doctor_env):
    test_app, settings, tmp_path, diag_dir = doctor_env

    # First verify honest untrained state before any model checkpoint exists
    with TestClient(test_app) as client_a, TestClient(test_app) as client_b:
        status_untrained = client_a.get("/api/v1/plant-doctor/status").json()
        assert status_untrained["model_loaded"] is False
        assert status_untrained["evaluation_metrics"] is None

        # Unauthenticated diagnose must fail
        unauth = client_a.post(
            "/api/v1/plant-doctor/diagnose",
            files={"image": ("leaf.png", _image_to_png_bytes(_make_textured_leaf_image()), "image/png")},
        )
        assert unauth.status_code in (401, 403)

        _register_user(client_a, "Doctor Alice", "dralice@example.com")

        # Create a plant to link diagnosis scans to
        plant = client_a.post(
            "/api/v1/plants",
            headers=_csrf_headers(client_a),
            json={
                "name": "Patio Tomato",
                "species": "Solanum lycopersicum",
                "category": "flowering",
                "environment": "outdoor",
                "watering_preference": "Regular morning soak",
                "watering_frequency_days": 3,
            },
        ).json()

        # Upload good leaf while model is untrained -> honest "model_not_trained" response
        untrained_diag = client_a.post(
            "/api/v1/plant-doctor/diagnose",
            headers=_csrf_headers(client_a),
            files={"image": ("leaf.png", _image_to_png_bytes(_make_textured_leaf_image()), "image/png")},
            data={"plant_id": str(plant["id"])},
        )
        assert untrained_diag.status_code == 201
        assert untrained_diag.json()["outcome_status"] == "model_not_trained"
        assert untrained_diag.json()["predicted_label"] is None

        # Train a real miniature checkpoint and activate it on settings
        ds_dir = tmp_path / "api_pv"
        ckpt_dir = tmp_path / "api_ckpt"
        for cls_idx, cls_name in enumerate(("Tomato___Early_blight", "Tomato___healthy")):
            (ds_dir / cls_name).mkdir(parents=True, exist_ok=True)
            for i in range(6):
                _make_textured_leaf_image(
                    spot_rgb=(150, 75, 25) if cls_idx == 0 else None,
                    seed=cls_idx * 50 + i,
                ).save(ds_dir / cls_name / f"img_{i}.png")

        run_training_pipeline(
            ds_dir,
            ckpt_dir,
            backbone="mobilenet_v3_small",
            pretrained=False,
            batch_size=3,
            warmup_epochs=1,
            finetune_epochs=1,
            confidence_threshold=0.35,
            entropy_threshold=0.99,
            margin_threshold=0.0,
            use_dhash=False,
        )

        settings.ai_model_path = str(ckpt_dir / "plant_disease_model.pt")
        settings.ai_class_map_path = str(ckpt_dir / "class_indices.json")
        reset_predictor_cache()

        status_ready = client_a.get("/api/v1/plant-doctor/status").json()
        assert status_ready["model_loaded"] is True
        assert status_ready["evaluation_metrics"] is not None

        # Reject unsupported file type
        bad_mime = client_a.post(
            "/api/v1/plant-doctor/diagnose",
            headers=_csrf_headers(client_a),
            files={"image": ("notes.txt", b"hello", "text/plain")},
        )
        assert bad_mime.status_code == 400

        # Blurry image triggers quality gate instead of forced disease diagnosis
        blurry_img = _make_textured_leaf_image().filter(ImageFilter.GaussianBlur(radius=9))
        blur_diag = client_a.post(
            "/api/v1/plant-doctor/diagnose",
            headers=_csrf_headers(client_a),
            files={"image": ("blur.png", _image_to_png_bytes(blurry_img), "image/png")},
        )
        assert blur_diag.status_code == 201
        assert blur_diag.json()["outcome_status"] == "unsuitable_image"
        assert "blurry" in blur_diag.json()["quality"]["issues"]

        # Valid leaf photograph runs PyTorch classifier & stores DB scan + linked PlantHealthReport
        diag_res = client_a.post(
            "/api/v1/plant-doctor/diagnose",
            headers=_csrf_headers(client_a),
            files={"image": ("tomato_leaf.png", _image_to_png_bytes(_make_textured_leaf_image(spot_rgb=(150, 75, 25))), "image/png")},
            data={"plant_id": str(plant["id"])},
        )
        assert diag_res.status_code == 201
        scan = diag_res.json()
        assert scan["outcome_status"] in ("diagnosed", "uncertain")
        assert scan["quality"]["is_suitable"] is True
        assert scan["plain_summary"]

        # Owner can view history & download scan image
        scans = client_a.get("/api/v1/plant-doctor/scans").json()
        assert len(scans) == 3
        img_download = client_a.get(scan["image_url"])
        assert img_download.status_code == 200
        assert img_download.headers["content-type"] == "image/webp"

        # Cross-user isolation: User B cannot view, download, or delete Alice's scan
        _register_user(client_b, "User Bob", "bobdoc@example.com")
        assert client_b.get("/api/v1/plant-doctor/scans").json() == []
        assert client_b.get(f"/api/v1/plant-doctor/scans/{scan['id']}").status_code == 404
        assert client_b.get(scan["image_url"]).status_code == 404
        assert (
            client_b.delete(
                f"/api/v1/plant-doctor/scans/{scan['id']}",
                headers=_csrf_headers(client_b),
            ).status_code
            == 404
        )

        # Owner deletes scan cleanly
        del_scan = client_a.delete(
            f"/api/v1/plant-doctor/scans/{scan['id']}",
            headers=_csrf_headers(client_a),
        )
        assert del_scan.status_code == 200
        assert client_a.get(f"/api/v1/plant-doctor/scans/{scan['id']}").status_code == 404


def test_foliage_signal_differentiation_and_structured_care_output(tmp_path):
    """Ensure green vs brown/dried leaves produce distinct measured signals and valid care/reminder payloads."""
    predictor = PlantDiseasePredictor(
        weights_path=tmp_path / "missing_weights.pt",
        class_map_path=tmp_path / "missing_classes.json",
    )

    green_img = _make_textured_leaf_image()
    brown_img = Image.new("RGB", (320, 240), (225, 222, 212))
    px = brown_img.load()
    for y in range(40, 200):
        for x in range(60, 260):
            # Textured brown/dried foliage tone with contrast for focus sharpness
            delta = ((x * 7 + y * 13) % 35) - 15
            px[x, y] = (145 + delta, 88 + delta, 46)

    green_res = predictor.predict_pil(green_img)
    brown_res = predictor.predict_pil(brown_img)

    assert green_res["outcome_status"] == "model_not_trained"
    assert brown_res["outcome_status"] == "model_not_trained"
    assert green_res["quality"]["healthy_green_ratio"] > 0.5
    assert brown_res["quality"]["brown_necrosis_ratio"] > 0.5
    assert green_res["health_status_label"] == "Unable to Identify"
    assert brown_res["health_status_label"] == "Needs Attention"
    assert brown_res["severity_level"] == "Unable to determine"
    assert green_res["plain_summary"] != brown_res["plain_summary"]
    assert brown_res["what_to_avoid"]
    assert brown_res["recheck_window"]
    assert set(brown_res["care_recommendations"].keys()) == {
        "watering",
        "sunlight",
        "soil",
        "fertilizer",
        "other",
    }
    assert any(r["task_type"] == "soil_inspection" for r in brown_res["suggested_reminders"])
