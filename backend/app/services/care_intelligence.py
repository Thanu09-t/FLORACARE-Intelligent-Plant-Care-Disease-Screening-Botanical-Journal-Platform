"""Personalized care & watering intelligence engine factoring species, soil, pot, history, and weather."""

from datetime import datetime, timezone

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import ensure_utc, utc_now
from app.models.plant import CareTask, Plant, PlantHealthReport
from app.models.user import User
from app.schemas.modules import PersonalizedCareRecommendationResponse
from app.services.schedule_intelligence import suggest_schedules_for_plant
from app.services.weather_service import get_weather_summary


async def compute_personalized_care(
    db: AsyncSession, user: User, plant: Plant
) -> PersonalizedCareRecommendationResponse:
    """Compute contextual watering & care recommendations without relying on fixed day counts."""
    tz_name = (user.profile.timezone if user.profile else "UTC") or "UTC"
    location_str = user.profile.location if user.profile else None

    weather = await get_weather_summary(location_str)
    species_suggestions = suggest_schedules_for_plant(plant, user_timezone=tz_name)
    base_watering = next(
        (s for s in species_suggestions if s.task_type == "watering"),
        None,
    )
    interval_days = float(
        base_watering.recurrence_interval if base_watering else plant.watering_frequency_days
    )
    rationale: list[str] = []
    care_actions: list[str] = []

    if base_watering:
        rationale.append(f"Species & light baseline: {base_watering.rationale}")

    # 1. Pot size adjustment (small dries rapidly; large retains core moisture)
    pot_size = plant.pot_size or "medium"
    if pot_size == "small":
        interval_days *= 0.8
        rationale.append("Small pot volume dries faster and warrants earlier soil touch checks.")
    elif pot_size == "large":
        interval_days *= 1.25
        rationale.append("Large pot volume retains core root moisture longer—test deeper before watering.")

    # 2. Recent completed watering history
    last_water_task = await db.scalar(
        select(CareTask)
        .where(
            CareTask.user_id == user.id,
            CareTask.plant_id == plant.id,
            CareTask.task_type == "watering",
            CareTask.completed_at.is_not(None),
        )
        .order_by(desc(CareTask.completed_at))
    )
    last_watered = plant.last_watered_at or (last_water_task.completed_at if last_water_task else None)
    days_since_water = None
    if last_watered is not None:
        days_since_water = round(
            (utc_now() - ensure_utc(last_watered)).total_seconds() / 86400.0, 1
        )
        rationale.append(f"Last recorded watering was {days_since_water} day(s) ago.")
    else:
        rationale.append("No completed watering timestamp logged yet—rely on finger soil moisture test.")

    # 3. User soil moisture & plant health observations
    moisture_obs = (plant.soil_moisture_note or "").lower()
    latest_report = await db.scalar(
        select(PlantHealthReport)
        .where(PlantHealthReport.user_id == user.id, PlantHealthReport.plant_id == plant.id)
        .order_by(desc(PlantHealthReport.created_at))
    )
    if moisture_obs:
        rationale.append(f"Soil moisture note: '{plant.soil_moisture_note}'.")

    # 4. Weather intelligence
    watering_decision = "check_soil_first"
    headline = f"Check top 3–5 cm soil moisture before watering {plant.name}."

    rain_likely = weather.status == "live" and (
        (weather.rain_probability_pct or 0) >= 55
        or (weather.precipitation_mm or 0) >= 1.5
        or any(d.rain_probability_pct >= 60 for d in weather.forecast_days[:2])
    )
    extreme_heat = weather.status == "live" and (weather.temperature_c or 20) >= 31.0

    if any(w in moisture_obs for w in ("wet", "damp", "soggy", "moist")):
        watering_decision = "delay_due_to_rain_or_moisture"
        headline = f"Hold watering for {plant.name} — soil observation indicates lingering moisture."
        interval_days *= 1.2
        care_actions.append("Allow upper root zone to dry slightly before next watering.")
    elif plant.environment == "outdoor" and rain_likely:
        watering_decision = "delay_due_to_rain_or_moisture"
        headline = f"Delay outdoor watering for {plant.name} — rainfall is active or forecasted."
        care_actions.append("Verify pot drainage holes stay unobstructed ahead of rain.")
    elif extreme_heat:
        watering_decision = "urgent_heat_check"
        headline = f"Heat inspection advised for {plant.name} ({weather.temperature_c}°C)."
        interval_days *= 0.85
        care_actions.append("Inspect leaves for midday wilt and water early morning only if soil is dry.")
    elif any(w in moisture_obs for w in ("dry", "crumbly", "bone")) or (
        days_since_water is not None and days_since_water >= interval_days
    ):
        watering_decision = "water_soon"
        headline = f"Soil check likely due for {plant.name} — water deeply if dry 3–5 cm down."
        care_actions.append("Water thoroughly until runoff appears, then empty the saucer after 15 minutes.")
    else:
        care_actions.append("Test soil moisture manually instead of watering strictly by calendar days.")

    if plant.health_status != "healthy" or (latest_report and latest_report.status != "healthy"):
        rationale.append(
            f"Plant health status is '{plant.health_status.replace('_', ' ')}' — avoid stressing roots with excess water or fertilizer."
        )
        care_actions.append("Pause strong fertilizer until new healthy growth resumes.")

    if weather.status == "live":
        rationale.append(
            f"Live weather in {weather.location}: {weather.temperature_c}°C, {weather.humidity_pct}% RH, {weather.rain_probability_pct}% rain probability."
        )

    month = datetime.now(timezone.utc).month
    if month in (12, 1, 2):
        seasonal = "Winter / Cool Season: Lower evaporation and slower growth mean longer intervals between waterings."
        interval_days *= 1.2
    elif month in (6, 7, 8):
        seasonal = "Summer / Warm Season: Higher transpiration increases check frequency; avoid midday sun-scald when misting."
    else:
        seasonal = "Spring / Autumn Transition: Monitor daylight shifts and prune dead growth cleanly."

    return PersonalizedCareRecommendationResponse(
        plant_id=plant.id,
        plant_name=plant.name,
        species=plant.species,
        watering_decision=watering_decision,
        headline=headline,
        suggested_interval_days=max(2, min(45, round(interval_days))),
        rationale=rationale,
        care_actions=care_actions,
        seasonal_guidance=seasonal,
        weather=weather,
        inputs_considered={
            "species": plant.species or "Not specified",
            "environment": plant.environment,
            "sunlight": plant.sunlight.replace("_", " "),
            "soil_type": plant.soil_type or "Standard mix",
            "pot_size": pot_size,
            "health_status": plant.health_status,
            "last_watered": str(days_since_water) + "d ago" if days_since_water is not None else "Not yet logged",
            "weather_status": weather.status,
        },
    )
