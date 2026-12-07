"""Intelligent schedule suggestion and condition-based adaptation engine."""

from datetime import datetime, time, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import ensure_utc, utc_now
from app.models.plant import CareTask, Plant, PlantHealthReport
from app.models.user import User
from app.schemas.plant import (
    CareTaskResponse,
    ConditionAdaptationResult,
    SuggestedScheduleItem,
)
from app.services.recurrence import compute_legacy_recurrence_days, get_zone

# Species / leaf breed heuristics so every plant gets breed-appropriate water & light schedules
_SPECIES_BASE_WATERING_DAYS: list[tuple[tuple[str, ...], int, str]] = [
    (("cactus", "cactaceae", "echinocactus", "opuntia", "lithops"), 18, "Arid desert morphology stores water in stems."),
    (("succulent", "aloe", "haworthia", "echeveria", "jade", "crassula", "sansevieria", "snake plant", "dracaena trifasciata", "zamioculcas", "zz plant"), 14, "Fleshy leaves or rhizomes tolerate extended dry-down cycles."),
    (("orchid", "phalaenopsis"), 9, "Epiphytic bark media drains rapidly and prefers soak-and-dry cycles."),
    (("fern", "adiantum", "maidenhair", "calathea", "maranta", "peace lily", "spathiphyllum", "areca", "palm"), 4, "Fine roots and thin foliage prefer consistent moisture without soggy soil."),
    (("tomato", "cucumber", "pepper", "vegetable", "basil", "tulsi", "holy basil", "ocimum tenuiflorum", "mint", "coriander", "cilantro", "parsley", "herb"), 3, "Active culinary herbs and fruiting crops transpire quickly in warm light."),
    (("strawberry", "lemon", "citrus", "fruit"), 4, "Fruiting crops benefit from steady root-zone hydration without standing water."),
    (("rosemary", "lavender", "thyme", "sage", "olive", "olea"), 9, "Mediterranean woody roots prefer airy soil that dries partway between waterings."),
    (("monstera", "philodendron", "pothos", "money plant", "epipremnum", "ficus", "rubber", "dracaena", "spider plant", "chlorophytum", "croton"), 7, "Tropical foliage thrives when the top 3–5 cm dry between waterings."),
    (("rose", "hibiscus", "jasmine", "bougainvillea", "begonia"), 5, "Flowering foliage balances steady hydration during bud set with good airflow."),
]

_CATEGORY_DEFAULTS: dict[str, int] = {
    "indoor_plant": 7,
    "outdoor_plant": 5,
    "foliage": 7,
    "flowering": 6,
    "succulent": 14,
    "cactus": 18,
    "herb": 4,
    "vegetable": 3,
    "fruit": 4,
    "fern": 4,
    "climbing": 6,
    "tree": 9,
    "other": 7,
}


def _next_morning_utc(tz_name: str, days_ahead: int, hour: int = 9) -> datetime:
    tz = get_zone(tz_name)
    local_now = utc_now().astimezone(tz)
    target_date = local_now.date() + timedelta(days=days_ahead)
    target_dt = datetime.combine(target_date, time(hour=hour, minute=0), tzinfo=tz)
    if target_dt <= local_now:
        target_dt += timedelta(days=1)
    return target_dt.astimezone(timezone.utc)


def suggest_schedules_for_plant(
    plant: Plant, *, user_timezone: str = "UTC"
) -> list[SuggestedScheduleItem]:
    """Generate adaptive multi-activity care schedules based on species and environment."""
    species_text = f"{plant.name} {plant.species or ''} {plant.soil_type or ''}".lower()

    base_days = _CATEGORY_DEFAULTS.get(plant.category, 7)
    species_reason = f"Baseline for {plant.category} plants."

    for keywords, days, reason in _SPECIES_BASE_WATERING_DAYS:
        if any(kw in species_text for kw in keywords):
            base_days = days
            species_reason = reason
            break

    # Adjust watering cadence for environment, sunlight, and soil drainage (never fixed!)
    adjusted_days = float(base_days)
    factors: list[str] = [species_reason]

    if plant.environment == "outdoor":
        adjusted_days *= 0.85
        factors.append("Outdoor airflow increases evaporation.")
    if plant.sunlight == "full_sun":
        adjusted_days *= 0.85
        factors.append("Full sun drives higher transpiration.")
    elif plant.sunlight == "partial_sun":
        adjusted_days *= 0.95
        factors.append("Partial sunlight balances steady growth and moderate evaporation.")
    elif plant.sunlight == "partial_shade":
        adjusted_days *= 1.1
        factors.append("Partial shade moderates surface evaporation.")
    elif plant.sunlight == "shade":
        adjusted_days *= 1.25
        factors.append("Shaded placement retains potting moisture longer.")
    elif plant.sunlight == "low_light":
        adjusted_days *= 1.3
        factors.append("Low light slows moisture uptake to prevent root rot.")

    soil_lower = (plant.soil_type or "").lower()
    if any(word in soil_lower for word in ("grit", "sand", "pumice", "perlite", "bark", "cactus")):
        adjusted_days *= 0.9
        factors.append("Fast-draining substrate dries sooner.")
    elif any(word in soil_lower for word in ("clay", "peat", "heavy", "moisture")):
        adjusted_days *= 1.15
        factors.append("Moisture-retentive mix holds water longer.")

    watering_days = max(2, min(30, round(adjusted_days)))

    suggestions: list[SuggestedScheduleItem] = [
        SuggestedScheduleItem(
            task_type="watering",
            title=f"Check & water {plant.name}",
            recurrence_unit="custom_days",
            recurrence_interval=watering_days,
            recommended_first_due_at=_next_morning_utc(user_timezone, days_ahead=1, hour=8),
            rationale=f"Every {watering_days} days. " + " ".join(factors),
        ),
        SuggestedScheduleItem(
            task_type="soil_inspection",
            title=f"Soil moisture & drainage check ({plant.name})",
            recurrence_unit="weekly",
            recurrence_interval=1,
            recommended_first_due_at=_next_morning_utc(user_timezone, days_ahead=3, hour=9),
            rationale="Weekly finger-depth soil check ensures watering adapts to seasonal humidity rather than rigid calendar habits.",
        ),
        SuggestedScheduleItem(
            task_type="pest_inspection",
            title=f"Underside leaf & stem pest scan ({plant.name})",
            recurrence_unit="weekly",
            recurrence_interval=2,
            recommended_first_due_at=_next_morning_utc(user_timezone, days_ahead=5, hour=10),
            rationale="Biweekly checks catch spider mites, aphids, or mealybugs before infestations spread.",
        ),
        SuggestedScheduleItem(
            task_type="sunlight_check",
            title=f"Rotate canopy & assess sunlight ({plant.name})",
            recurrence_unit="weekly",
            recurrence_interval=1,
            recommended_first_due_at=_next_morning_utc(user_timezone, days_ahead=4, hour=10),
            rationale=f"Balances growth symmetry under {plant.sunlight.replace('_', ' ')} conditions.",
        ),
    ]

    if plant.category in ("foliage", "indoor_plant", "tree", "climbing", "flowering"):
        suggestions.append(
            SuggestedScheduleItem(
                task_type="leaf_cleaning",
                title=f"Wipe dust from foliage ({plant.name})",
                recurrence_unit="weekly",
                recurrence_interval=2,
                recommended_first_due_at=_next_morning_utc(user_timezone, days_ahead=6, hour=11),
                rationale="Clean leaf surfaces maximize photosynthesis and reveal early fungal spotting.",
            )
        )

    if plant.category not in ("succulent", "cactus"):
        fert_months = 1 if plant.category in ("flowering", "herb", "vegetable", "fruit") else 1
        suggestions.append(
            SuggestedScheduleItem(
                task_type="fertilizing",
                title=f"Balanced nutrient feeding ({plant.name})",
                recurrence_unit="monthly",
                recurrence_interval=fert_months,
                recommended_first_due_at=_next_morning_utc(user_timezone, days_ahead=14, hour=9),
                rationale="Monthly feeding during active growth replenishes container micronutrients without salt buildup.",
            )
        )

    suggestions.extend(
        [
            SuggestedScheduleItem(
                task_type="pruning",
                title=f"Trim spent leaves & check shape ({plant.name})",
                recurrence_unit="monthly",
                recurrence_interval=1,
                recommended_first_due_at=_next_morning_utc(user_timezone, days_ahead=10, hour=10),
                rationale="Monthly light pruning removes yellowing foliage and encourages bushier nodes.",
            ),
            SuggestedScheduleItem(
                task_type="repotting",
                title=f"Inspect rootbound status & pot fit ({plant.name})",
                recurrence_unit="monthly",
                recurrence_interval=6,
                recommended_first_due_at=_next_morning_utc(user_timezone, days_ahead=30, hour=10),
                rationale="Semiannual root check determines if a larger pot or fresh aeration substrate is needed.",
            ),
            SuggestedScheduleItem(
                task_type="seasonal_maintenance",
                title=f"Seasonal light & cadence review ({plant.name})",
                recurrence_unit="monthly",
                recurrence_interval=3,
                recommended_first_due_at=_next_morning_utc(user_timezone, days_ahead=21, hour=9),
                rationale="Quarterly transition check adjusts watering and indoor placement as day length shifts.",
            ),
        ]
    )

    return suggestions


async def apply_suggested_schedules(
    db: AsyncSession,
    user: User,
    plant: Plant,
    *,
    task_types: list[str] | None = None,
    task_timezone: str | None = None,
    overrides: list | None = None,
) -> list[CareTask]:
    """Persist suggested schedules without creating duplicate active tasks of the same type."""
    tz_name = task_timezone or (user.profile.timezone if user.profile else "UTC") or "UTC"
    suggestions = suggest_schedules_for_plant(plant, user_timezone=tz_name)
    selected_types = set(task_types) if task_types else None
    override_map = {ov.task_type: ov for ov in (overrides or [])}

    existing_active = list(
        (
            await db.scalars(
                select(CareTask).where(
                    CareTask.user_id == user.id,
                    CareTask.plant_id == plant.id,
                    CareTask.completed_at.is_(None),
                )
            )
        ).all()
    )
    active_by_type = {t.task_type: t for t in existing_active}

    changed: list[CareTask] = []
    for item in suggestions:
        if selected_types is not None and item.task_type not in selected_types:
            continue

        ov = override_map.get(item.task_type)
        rec_unit = ov.recurrence_unit if ov and ov.recurrence_unit else item.recurrence_unit
        rec_interval = ov.recurrence_interval if ov and ov.recurrence_interval else item.recurrence_interval
        if ov and ov.first_due_at:
            raw_due = ov.first_due_at
            if raw_due.tzinfo is None:
                due_at = raw_due.replace(tzinfo=get_zone(tz_name)).astimezone(timezone.utc)
            else:
                due_at = ensure_utc(raw_due)
        else:
            due_at = item.recommended_first_due_at
        legacy_days = compute_legacy_recurrence_days(rec_unit, rec_interval)

        if item.task_type in active_by_type:
            if ov is not None:
                existing_task = active_by_type[item.task_type]
                existing_task.due_at = due_at
                existing_task.snoozed_until = None
                existing_task.recurrence_unit = rec_unit
                existing_task.recurrence_interval = rec_interval
                existing_task.recurrence_days = legacy_days
                existing_task.task_timezone = tz_name
                existing_task.is_adaptive = True
                if item.task_type == "watering":
                    plant.watering_frequency_days = max(1, min(90, legacy_days or rec_interval))
                changed.append(existing_task)
            continue

        task = CareTask(
            plant_id=plant.id,
            user_id=user.id,
            task_type=item.task_type,
            title=item.title,
            notes=item.rationale,
            due_at=due_at,
            recurrence_unit=rec_unit,
            recurrence_interval=rec_interval,
            recurrence_days=legacy_days,
            task_timezone=tz_name,
            is_adaptive=True,
            condition_note="Generated from species & environment profile",
        )
        db.add(task)
        changed.append(task)
        active_by_type[item.task_type] = task

    if changed:
        await db.commit()
        for t in changed:
            await db.refresh(t)

    return changed


async def adapt_schedules_for_condition(
    db: AsyncSession,
    user: User,
    plant: Plant,
    *,
    condition: str,
    notes: str | None,
    serialize_fn,
) -> ConditionAdaptationResult:
    """Adapt active plant schedules and health state based on real grower observations."""
    tz_name = (user.profile.timezone if user.profile else "UTC") or "UTC"
    now = utc_now()

    pending_tasks = list(
        (
            await db.scalars(
                select(CareTask).where(
                    CareTask.user_id == user.id,
                    CareTask.plant_id == plant.id,
                    CareTask.completed_at.is_(None),
                )
            )
        ).all()
    )

    updated_tasks: list[CareTask] = []
    created_tasks: list[CareTask] = []
    summary = ""

    if condition == "soil_still_wet":
        for t in pending_tasks:
            if t.task_type == "watering":
                t.due_at = max(ensure_utc(t.due_at), now) + timedelta(days=3)
                t.snoozed_until = None
                t.recurrence_unit = "custom_days"
                t.recurrence_interval = min(45, (t.recurrence_days or plant.watering_frequency_days) + 2)
                t.recurrence_days = t.recurrence_interval
                t.is_adaptive = True
                t.condition_note = "Delayed +3d because soil remains moist"
                updated_tasks.append(t)
        plant.watering_frequency_days = min(45, plant.watering_frequency_days + 2)
        summary = "Postponed pending watering by 3 days and extended watering interval by 2 days."

    elif condition == "wilting_dry":
        has_watering = False
        for t in pending_tasks:
            if t.task_type == "watering":
                has_watering = True
                t.due_at = now
                t.snoozed_until = None
                t.recurrence_unit = "custom_days"
                t.recurrence_interval = max(2, (t.recurrence_days or plant.watering_frequency_days) - 1)
                t.recurrence_days = t.recurrence_interval
                t.is_adaptive = True
                t.condition_note = "Moved to immediate attention due to dry wilt"
                updated_tasks.append(t)
        if not has_watering:
            new_t = CareTask(
                plant_id=plant.id,
                user_id=user.id,
                task_type="watering",
                title=f"Immediate watering check ({plant.name})",
                notes=notes or "Triggered by wilting/dry observation",
                due_at=now,
                recurrence_unit="custom_days",
                recurrence_interval=max(2, plant.watering_frequency_days - 1),
                recurrence_days=max(2, plant.watering_frequency_days - 1),
                task_timezone=tz_name,
                is_adaptive=True,
                condition_note="Immediate watering scheduled from wilt report",
            )
            db.add(new_t)
            created_tasks.append(new_t)
        plant.watering_frequency_days = max(2, plant.watering_frequency_days - 1)
        summary = "Moved watering to immediate priority and shortened watering cadence by 1 day."

    elif condition == "pest_spotted":
        plant.health_status = "needs_attention"
        for t_type, title in (
            ("pest_inspection", f"Pest treatment & follow-up ({plant.name})"),
            ("leaf_cleaning", f"Clean affected foliage ({plant.name})"),
        ):
            new_t = CareTask(
                plant_id=plant.id,
                user_id=user.id,
                task_type=t_type,
                title=title,
                notes=notes or "Scheduled after pest sighting",
                due_at=now + timedelta(hours=1),
                recurrence_unit="daily",
                recurrence_interval=3,
                recurrence_days=3,
                task_timezone=tz_name,
                is_adaptive=True,
                condition_note="Follow-up after pest observation",
            )
            db.add(new_t)
            created_tasks.append(new_t)
        db.add(
            PlantHealthReport(
                plant_id=plant.id,
                user_id=user.id,
                status="needs_attention",
                summary="Pests spotted — follow-up inspection scheduled",
                details=notes,
                source="manual_note",
            )
        )
        summary = "Flagged plant as Needs Attention and scheduled 3-day pest & leaf cleaning follow-ups."

    elif condition == "yellowing_leaves":
        plant.health_status = "needs_attention"
        for t_type, title in (
            ("soil_inspection", f"Check root moisture & drainage ({plant.name})"),
            ("sunlight_check", f"Evaluate light intensity ({plant.name})"),
        ):
            new_t = CareTask(
                plant_id=plant.id,
                user_id=user.id,
                task_type=t_type,
                title=title,
                notes=notes or "Triggered by yellowing leaves observation",
                due_at=now + timedelta(hours=2),
                recurrence_unit="none",
                recurrence_interval=1,
                task_timezone=tz_name,
                is_adaptive=True,
                condition_note="Diagnostic check for yellowing leaves",
            )
            db.add(new_t)
            created_tasks.append(new_t)
        db.add(
            PlantHealthReport(
                plant_id=plant.id,
                user_id=user.id,
                status="needs_attention",
                summary="Yellowing leaves observed — soil & sunlight audit scheduled",
                details=notes,
                source="manual_note",
            )
        )
        summary = "Scheduled immediate soil moisture and sunlight checks to diagnose yellowing leaves."

    elif condition == "dormant_winter":
        for t in pending_tasks:
            if t.task_type == "watering":
                longer = min(60, round((t.recurrence_days or plant.watering_frequency_days) * 1.5))
                t.recurrence_unit = "custom_days"
                t.recurrence_interval = longer
                t.recurrence_days = longer
                t.due_at = max(ensure_utc(t.due_at), now) + timedelta(days=4)
                t.is_adaptive = True
                t.condition_note = "Extended interval for winter dormancy"
                updated_tasks.append(t)
            elif t.task_type == "fertilizing":
                t.due_at = max(ensure_utc(t.due_at), now) + timedelta(days=45)
                t.is_adaptive = True
                t.condition_note = "Fertilizing paused during dormancy"
                updated_tasks.append(t)
        plant.watering_frequency_days = min(60, round(plant.watering_frequency_days * 1.5))
        summary = "Extended watering intervals by 50% and paused fertilizing for seasonal dormancy."

    elif condition == "active_growth":
        has_fert = any(t.task_type == "fertilizing" for t in pending_tasks)
        if not has_fert:
            fert = CareTask(
                plant_id=plant.id,
                user_id=user.id,
                task_type="fertilizing",
                title=f"Growing season feed ({plant.name})",
                notes=notes or "Scheduled for active new leaf/shoot growth",
                due_at=_next_morning_utc(tz_name, days_ahead=2, hour=9),
                recurrence_unit="monthly",
                recurrence_interval=1,
                recurrence_days=30,
                task_timezone=tz_name,
                is_adaptive=True,
                condition_note="Added for active growth flush",
            )
            db.add(fert)
            created_tasks.append(fert)
        summary = "Confirmed active growth cadence and ensured monthly nutrient feeding is scheduled."

    await db.commit()
    for t in updated_tasks + created_tasks:
        await db.refresh(t)

    return ConditionAdaptationResult(
        plant_id=plant.id,
        condition=condition,
        summary=summary,
        updated_tasks=[serialize_fn(t, plant.name) for t in updated_tasks],
        created_tasks=[serialize_fn(t, plant.name) for t in created_tasks],
    )
