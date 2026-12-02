"""REST endpoints for AI Plant Doctor status, diagnosis, history filtering, and follow-ups."""

from datetime import date

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_csrf
from app.core.database import get_db
from app.models.user import User
from app.schemas.auth import MessageResponse
from app.schemas.plant_doctor import (
    DiagnosisObservationRequest,
    DiagnosisScanResponse,
    PlantDoctorStatusResponse,
)
from app.services.plant_doctor_service import (
    add_diagnosis_follow_up,
    analyze_and_store_diagnosis,
    delete_owned_diagnosis_scan,
    get_model_status,
    get_owned_diagnosis_scan,
    list_user_diagnosis_scans,
    resolve_follow_up_image_path,
    resolve_owned_scan_image_path,
    update_scan_observation,
)

router = APIRouter(prefix="/plant-doctor", tags=["plant-doctor"])


@router.get(
    "/status",
    response_model=PlantDoctorStatusResponse,
    summary="Inspect AI model readiness and real evaluation metrics",
)
async def read_plant_doctor_status() -> PlantDoctorStatusResponse:
    """Return honest model load state, classes, and measured evaluation metrics if trained."""
    return get_model_status()


@router.post(
    "/diagnose",
    response_model=DiagnosisScanResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
    summary="Upload a leaf photograph for quality check and AI disease classification",
)
async def diagnose_leaf_image(
    image: UploadFile = File(...),
    plant_id: int | None = Form(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DiagnosisScanResponse:
    """Analyze an uploaded leaf photograph with PyTorch and persist the diagnosis record."""
    return await analyze_and_store_diagnosis(db, user, image, plant_id=plant_id)


@router.get(
    "/scans",
    response_model=list[DiagnosisScanResponse],
    summary="List current user's saved AI Plant Doctor diagnosis scans",
)
async def list_my_diagnosis_scans(
    plant_id: int | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    tz: str | None = Query(default=None, max_length=64),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[DiagnosisScanResponse]:
    """Return diagnosis history strictly owned by the authenticated user."""
    effective_tz = tz or (user.profile.timezone if user.profile else "UTC")
    return await list_user_diagnosis_scans(
        db,
        user.id,
        plant_id=plant_id,
        date_from=date_from,
        date_to=date_to,
        tz_name=effective_tz,
    )


@router.get(
    "/scans/{scan_id}",
    response_model=DiagnosisScanResponse,
    summary="Fetch a single diagnosis scan belonging to current user",
)
async def read_my_diagnosis_scan(
    scan_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DiagnosisScanResponse:
    """Return a single diagnosis scan strictly owned by the current user."""
    return await get_owned_diagnosis_scan(db, user.id, scan_id)


@router.patch(
    "/scans/{scan_id}/observation",
    response_model=DiagnosisScanResponse,
    dependencies=[Depends(require_csrf)],
    summary="Save personal observation notes on an owned diagnosis scan",
)
async def save_my_scan_observation(
    scan_id: int,
    payload: DiagnosisObservationRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DiagnosisScanResponse:
    """Update grower observation notes on a saved diagnosis record."""
    return await update_scan_observation(db, user.id, scan_id, payload)


@router.post(
    "/scans/{scan_id}/follow-ups",
    response_model=DiagnosisScanResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
    summary="Add a chronological follow-up log and optional photo to a diagnosis scan",
)
async def create_my_scan_follow_up(
    scan_id: int,
    symptom_status: str = Form(default="stable"),
    notes: str = Form(...),
    image: UploadFile | None = File(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DiagnosisScanResponse:
    """Attach a follow-up symptom observation and photo to track recovery."""
    return await add_diagnosis_follow_up(
        db,
        user.id,
        scan_id,
        symptom_status=symptom_status,
        notes=notes,
        image=image,
    )


@router.get(
    "/scans/{scan_id}/follow-ups/{follow_up_id}/image",
    summary="Serve a private diagnosis follow-up photo strictly to its owner",
)
async def download_follow_up_image(
    scan_id: int,
    follow_up_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    """Serve stored follow-up WebP photograph after verifying user ownership."""
    file_path = await resolve_follow_up_image_path(db, user.id, scan_id, follow_up_id)
    return FileResponse(
        path=file_path,
        media_type="image/webp",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@router.delete(
    "/scans/{scan_id}",
    response_model=MessageResponse,
    dependencies=[Depends(require_csrf)],
    summary="Delete a saved diagnosis scan",
)
async def remove_my_diagnosis_scan(
    scan_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Remove a diagnosis scan and delete its stored photograph."""
    await delete_owned_diagnosis_scan(db, user.id, scan_id)
    return MessageResponse(message="Diagnosis scan deleted.")


@router.get(
    "/scans/{scan_id}/image",
    summary="Serve a private diagnosis image strictly to its owner",
)
async def download_my_scan_image(
    scan_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    """Serve stored diagnosis WebP photograph after verifying user ownership."""
    file_path = await resolve_owned_scan_image_path(db, user.id, scan_id)
    return FileResponse(
        path=file_path,
        media_type="image/webp",
        headers={"Cache-Control": "private, max-age=3600"},
    )
