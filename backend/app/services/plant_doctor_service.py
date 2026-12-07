"""Backend service bridging authenticated uploads, PyTorch inference, and DB persistence."""

import io
import json
import sys
import uuid
from datetime import date, datetime, time, timezone
from functools import lru_cache
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import PROJECT_ROOT, get_settings
from app.models.diagnosis import DiagnosisFollowUp, DiagnosisScan
from app.models.plant import Plant, PlantHealthReport
from app.models.user import User
from app.schemas.plant_doctor import (
    AlternativeDiagnosis,
    CareRecommendationsBlock,
    DiagnosisFollowUpResponse,
    DiagnosisObservationRequest,
    DiagnosisScanResponse,
    ImageQualitySummary,
    PlantDoctorStatusResponse,
    SuggestedCareReminder,
)
from app.services.plant_service import get_owned_plant
from app.services.recurrence import get_zone
from app.utils.images import (
    ALLOWED_IMAGE_CONTENT_TYPES,
    remove_stored_webp,
    resolve_stored_webp,
    sanitize_and_save_webp,
)

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ai.inference.predictor import PlantDiseasePredictor  # noqa: E402


def _resolve_project_path(raw_path: str) -> Path:
    path = Path(raw_path)
    return path if path.is_absolute() else (PROJECT_ROOT / path)


@lru_cache(maxsize=1)
def get_predictor() -> PlantDiseasePredictor:
    """Return cached PlantDiseasePredictor pointing to configured checkpoint files."""
    settings = get_settings()
    weights_path = _resolve_project_path(settings.ai_model_path)
    class_map_path = _resolve_project_path(settings.ai_class_map_path)
    return PlantDiseasePredictor(
        weights_path=weights_path,
        class_map_path=class_map_path,
    )


def reset_predictor_cache() -> None:
    """Clear predictor cache (used after training or in automated test fixtures)."""
    get_predictor.cache_clear()


def get_model_status() -> PlantDoctorStatusResponse:
    predictor = get_predictor()
    return PlantDoctorStatusResponse(**predictor.status_summary())


def _serialize_scan(
    scan: DiagnosisScan, plant_name: str | None = None
) -> DiagnosisScanResponse:
    settings = get_settings()
    quality = json.loads(scan.quality_json)
    alternatives = json.loads(scan.alternatives_json)
    report = json.loads(scan.report_json)
    follow_ups = [
        DiagnosisFollowUpResponse(
            id=fu.id,
            scan_id=fu.scan_id,
            plant_id=fu.plant_id,
            image_url=(
                f"{settings.api_v1_prefix}/plant-doctor/scans/{scan.id}/follow-ups/{fu.id}/image"
                if fu.image_filename
                else None
            ),
            symptom_status=fu.symptom_status,
            notes=fu.notes,
            created_at=fu.created_at,
        )
        for fu in (scan.follow_ups or [])
    ]

    return DiagnosisScanResponse(
        id=scan.id,
        plant_id=scan.plant_id,
        plant_name=plant_name,
        image_url=f"{settings.api_v1_prefix}/plant-doctor/scans/{scan.id}/image",
        outcome_status=scan.outcome_status,
        model_version=scan.model_version,
        identified_plant=scan.identified_plant,
        predicted_label=scan.predicted_label,
        most_likely_problem=scan.most_likely_problem,
        disease_category=scan.disease_category,
        calibrated_confidence=scan.calibrated_confidence,
        quality=quality,
        alternatives=alternatives,
        uncertainty_reasons=report.get("uncertainty_reasons", []),
        health_status_label=report.get(
            "health_status_label",
            "Healthy"
            if scan.outcome_status == "diagnosed" and scan.disease_category == "healthy"
            else ("Possible Disease" if scan.outcome_status == "diagnosed" else "Unable to Identify"),
        ),
        severity_level=report.get(
            "severity_level",
            "Low"
            if scan.outcome_status == "diagnosed" and scan.disease_category == "healthy"
            else "Unable to determine",
        ),
        issue_domain=report.get("issue_domain", ""),
        symptoms=report.get("symptoms", []),
        possible_causes=report.get("possible_causes", []),
        recommended_solutions=report.get("recommended_solutions", []),
        what_to_avoid=report.get("what_to_avoid", []),
        recheck_window=report.get("recheck_window", ""),
        care_recommendations=(
            CareRecommendationsBlock(**report["care_recommendations"])
            if isinstance(report.get("care_recommendations"), dict)
            else None
        ),
        suggested_reminders=[
            SuggestedCareReminder(**item)
            for item in report.get("suggested_reminders", [])
            if isinstance(item, dict)
        ],
        preventive_measures=report.get("preventive_measures", []),
        when_to_seek_expert=report.get("when_to_seek_expert", ""),
        plain_summary=report.get("plain_summary", ""),
        observation_notes=scan.observation_notes,
        follow_ups=follow_ups,
        created_at=scan.created_at,
    )


async def analyze_and_store_diagnosis(
    db: AsyncSession,
    user: User,
    file: UploadFile,
    *,
    plant_id: int | None = None,
) -> DiagnosisScanResponse:
    """Validate uploaded photo, assess quality, run PyTorch classifier, and store result."""
    settings = get_settings()

    linked_plant: Plant | None = None
    if plant_id is not None:
        linked_plant = await get_owned_plant(db, user.id, plant_id)

    if file.content_type not in ALLOWED_IMAGE_CONTENT_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file format. Upload a JPEG, PNG, or WebP photograph.",
        )

    raw_bytes = await file.read(settings.max_diagnosis_image_bytes + 1)
    if not raw_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded image file is empty.",
        )
    if len(raw_bytes) > settings.max_diagnosis_image_bytes:
        max_mb = round(settings.max_diagnosis_image_bytes / (1024 * 1024))
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Diagnosis photograph must be {max_mb} MB or smaller.",
        )

    try:
        with Image.open(io.BytesIO(raw_bytes)) as check_img:
            check_img.verify()

        with Image.open(io.BytesIO(raw_bytes)) as source_img:
            transposed = ImageOps.exif_transpose(source_img).convert("RGB")
            predictor = get_predictor()
            result = predictor.predict_pil(transposed)

            # Save sanitized EXIF-stripped WebP copy for private scan history
            archival = transposed.copy()
            archival.thumbnail((1400, 1400), resample=Image.Resampling.LANCZOS)
            new_filename = f"{uuid.uuid4().hex}.webp"
            destination = settings.diagnosis_upload_dir / new_filename
            archival.save(destination, format="WEBP", quality=88, method=6)
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Corrupted or unreadable image file. Please upload a valid photograph.",
        ) from exc

    care_recs = dict(result.get("care_recommendations") or {})
    suggested_rems = [dict(r) for r in (result.get("suggested_reminders") or [])]

    if linked_plant is not None and care_recs:
        sunlight_labels = {
            "full_sun": "Full sun (6+ hrs direct light)",
            "partial_sun": "Partial sunlight (3–5 hrs light)",
            "bright_indirect": "Bright indirect light",
            "partial_shade": "Filtered / partial shade",
            "low_light": "Low to medium indoor light",
            "shade": "Cool / full shade",
        }
        sun_txt = sunlight_labels.get(linked_plant.sunlight, linked_plant.sunlight.replace("_", " "))
        soil_txt = linked_plant.soil_type or "Breathable well-draining potting mix"
        care_recs["watering"] = (
            f"Estimated baseline for {linked_plant.name}: roughly every {linked_plant.watering_frequency_days} day(s) "
            f"({linked_plant.watering_preference}). " + care_recs.get("watering", "")
        ).strip()
        care_recs["sunlight"] = (
            f"Profile setting: {linked_plant.environment} ({sun_txt}). "
            "Protect symptomatic leaves from harsh sudden midday glare."
        )
        care_recs["soil"] = (
            f"Recorded medium: {soil_txt} in a {linked_plant.pot_size} container. Ensure drainage holes stay clear."
        )
        if linked_plant.location_detail:
            care_recs["other"] = (
                f"Placement ({linked_plant.location_detail}): inspect leaf undersides weekly and maintain gentle airflow."
            )

        for rem in suggested_rems:
            title = str(rem.get("title") or "").strip()
            if linked_plant.name not in title:
                rem["title"] = f"{title} ({linked_plant.name})"

    report_payload = {
        "uncertainty_reasons": result.get("uncertainty_reasons", []),
        "health_status_label": result.get("health_status_label", "Unable to Identify"),
        "severity_level": result.get("severity_level", "Unable to determine"),
        "issue_domain": result.get("issue_domain", ""),
        "symptoms": result.get("symptoms", []),
        "possible_causes": result.get("possible_causes", []),
        "recommended_solutions": result.get("recommended_solutions", []),
        "what_to_avoid": result.get("what_to_avoid", []),
        "recheck_window": result.get("recheck_window", ""),
        "care_recommendations": care_recs or None,
        "suggested_reminders": suggested_rems,
        "preventive_measures": result.get("preventive_measures", []),
        "when_to_seek_expert": result.get("when_to_seek_expert", ""),
        "plain_summary": result.get("plain_summary", ""),
    }

    scan = DiagnosisScan(
        user_id=user.id,
        plant_id=linked_plant.id if linked_plant else None,
        image_filename=new_filename,
        outcome_status=result["outcome_status"],
        model_version=result["model_version"],
        identified_plant=result.get("identified_plant"),
        predicted_label=result.get("predicted_label"),
        most_likely_problem=result["most_likely_problem"],
        disease_category=result["disease_category"],
        calibrated_confidence=result.get("calibrated_confidence"),
        quality_json=json.dumps(result["quality"]),
        alternatives_json=json.dumps(result.get("alternatives", [])),
        report_json=json.dumps(report_payload),
    )
    db.add(scan)

    if linked_plant is not None and result["outcome_status"] == "diagnosed":
        is_healthy = result["disease_category"] == "healthy"
        report_status = "healthy" if is_healthy else "needs_attention"
        linked_plant.health_status = report_status
        db.add(
            PlantHealthReport(
                plant_id=linked_plant.id,
                user_id=user.id,
                status=report_status,
                summary=result["most_likely_problem"],
                details=result.get("plain_summary"),
                source="ai_model",
                confidence=result.get("calibrated_confidence"),
            )
        )

    await db.commit()
    await db.refresh(scan)
    return _serialize_scan(scan, linked_plant.name if linked_plant else None)


async def list_user_diagnosis_scans(
    db: AsyncSession,
    user_id: int,
    *,
    plant_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    tz_name: str | None = None,
) -> list[DiagnosisScanResponse]:
    """List past diagnosis scans belonging strictly to user_id with optional plant/date filters."""
    local_tz = get_zone(tz_name)
    stmt = (
        select(DiagnosisScan, Plant.name)
        .outerjoin(Plant, DiagnosisScan.plant_id == Plant.id)
        .where(DiagnosisScan.user_id == user_id)
    )
    if plant_id is not None:
        stmt = stmt.where(DiagnosisScan.plant_id == plant_id)
    if date_from is not None:
        start_utc = datetime.combine(date_from, time.min, tzinfo=local_tz).astimezone(
            timezone.utc
        )
        stmt = stmt.where(DiagnosisScan.created_at >= start_utc)
    if date_to is not None:
        end_utc = datetime.combine(date_to, time.max, tzinfo=local_tz).astimezone(
            timezone.utc
        )
        stmt = stmt.where(DiagnosisScan.created_at <= end_utc)

    rows = (
        await db.execute(stmt.order_by(desc(DiagnosisScan.created_at)).limit(60))
    ).all()
    return [_serialize_scan(scan, plant_name) for scan, plant_name in rows]


async def get_owned_diagnosis_scan(
    db: AsyncSession, user_id: int, scan_id: int
) -> DiagnosisScanResponse:
    row = (
        await db.execute(
            select(DiagnosisScan, Plant.name)
            .outerjoin(Plant, DiagnosisScan.plant_id == Plant.id)
            .where(DiagnosisScan.id == scan_id, DiagnosisScan.user_id == user_id)
        )
    ).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Diagnosis scan not found."
        )
    return _serialize_scan(row[0], row[1])


async def update_scan_observation(
    db: AsyncSession,
    user_id: int,
    scan_id: int,
    payload: DiagnosisObservationRequest,
) -> DiagnosisScanResponse:
    """Update personal observation notes on an owned diagnosis scan."""
    row = (
        await db.execute(
            select(DiagnosisScan, Plant.name)
            .outerjoin(Plant, DiagnosisScan.plant_id == Plant.id)
            .where(DiagnosisScan.id == scan_id, DiagnosisScan.user_id == user_id)
        )
    ).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Diagnosis scan not found."
        )
    scan, plant_name = row
    scan.observation_notes = (payload.observation_notes or "").strip() or None
    await db.commit()
    await db.refresh(scan)
    return _serialize_scan(scan, plant_name)


async def add_diagnosis_follow_up(
    db: AsyncSession,
    user_id: int,
    scan_id: int,
    *,
    symptom_status: str,
    notes: str,
    image: UploadFile | None = None,
) -> DiagnosisScanResponse:
    """Attach a chronological follow-up log and optional photo to an owned scan."""
    if symptom_status not in {"improving", "stable", "worsening"}:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="symptom_status must be improving, stable, or worsening.",
        )
    clean_notes = notes.strip()
    if len(clean_notes) < 2:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Follow-up notes must be at least 2 characters.",
        )

    row = (
        await db.execute(
            select(DiagnosisScan, Plant.name)
            .outerjoin(Plant, DiagnosisScan.plant_id == Plant.id)
            .where(DiagnosisScan.id == scan_id, DiagnosisScan.user_id == user_id)
        )
    ).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Diagnosis scan not found."
        )
    scan, plant_name = row

    settings = get_settings()
    stored_filename: str | None = None
    if image is not None and image.filename:
        stored_filename = await sanitize_and_save_webp(
            image,
            upload_dir=settings.diagnosis_upload_dir,
            max_bytes=settings.max_diagnosis_image_bytes,
            max_size=(1280, 1280),
            square_crop=False,
        )

    follow_up = DiagnosisFollowUp(
        scan_id=scan.id,
        plant_id=scan.plant_id,
        user_id=user_id,
        image_filename=stored_filename,
        symptom_status=symptom_status,
        notes=clean_notes,
    )
    db.add(follow_up)

    if scan.plant_id is not None:
        plant = await db.scalar(
            select(Plant).where(Plant.id == scan.plant_id, Plant.user_id == user_id)
        )
        if plant is not None:
            new_status = "needs_attention" if symptom_status == "worsening" else "monitoring"
            if symptom_status == "worsening" or (
                symptom_status == "improving" and plant.health_status == "needs_attention"
            ):
                plant.health_status = new_status
            db.add(
                PlantHealthReport(
                    plant_id=plant.id,
                    user_id=user_id,
                    status=new_status,
                    summary=f"Follow-up ({symptom_status}): {scan.most_likely_problem}",
                    details=clean_notes,
                    source="manual",
                )
            )

    await db.commit()
    await db.refresh(scan)
    return _serialize_scan(scan, plant_name)


async def resolve_follow_up_image_path(
    db: AsyncSession, user_id: int, scan_id: int, follow_up_id: int
) -> Path:
    settings = get_settings()
    follow_up = await db.scalar(
        select(DiagnosisFollowUp).where(
            DiagnosisFollowUp.id == follow_up_id,
            DiagnosisFollowUp.scan_id == scan_id,
            DiagnosisFollowUp.user_id == user_id,
        )
    )
    if follow_up is None or not follow_up.image_filename:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Follow-up image not found."
        )
    path = resolve_stored_webp(follow_up.image_filename, settings.diagnosis_upload_dir)
    if path is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Follow-up image not found."
        )
    return path


async def delete_owned_diagnosis_scan(
    db: AsyncSession, user_id: int, scan_id: int
) -> None:
    settings = get_settings()
    scan = await db.scalar(
        select(DiagnosisScan).where(
            DiagnosisScan.id == scan_id, DiagnosisScan.user_id == user_id
        )
    )
    if scan is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Diagnosis scan not found."
        )
    fnames = [scan.image_filename] + [
        fu.image_filename for fu in (scan.follow_ups or []) if fu.image_filename
    ]
    await db.delete(scan)
    await db.commit()
    for fname in fnames:
        remove_stored_webp(fname, settings.diagnosis_upload_dir)


async def resolve_owned_scan_image_path(
    db: AsyncSession, user_id: int, scan_id: int
) -> Path:
    settings = get_settings()
    scan = await db.scalar(
        select(DiagnosisScan).where(
            DiagnosisScan.id == scan_id, DiagnosisScan.user_id == user_id
        )
    )
    if scan is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Diagnosis image not found."
        )
    path = resolve_stored_webp(scan.image_filename, settings.diagnosis_upload_dir)
    if path is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Diagnosis image not found."
        )
    return path
