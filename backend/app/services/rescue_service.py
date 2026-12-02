"""Guided Plant Rescue Mode playbooks and user-isolated recovery plan persistence."""

import json
from datetime import timedelta

from fastapi import HTTPException, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import utc_now
from app.models.plant import CareTask, Plant
from app.models.rescue import RescuePlan
from app.models.user import User
from app.schemas.modules import (
    ConvertRescueRemindersResult,
    RescueFollowUpTemplate,
    RescuePlanCreateRequest,
    RescuePlanResponse,
    RescuePlanUpdateRequest,
    RescuePlaybookResponse,
)
from app.services.plant_service import get_owned_plant, serialize_care_task
from app.services.recurrence import compute_legacy_recurrence_days

_DISCLAIMER = (
    "Rescue guidance describes possible botanical causes and general recovery practices—not a "
    "confirmed laboratory or veterinary diagnosis. Distinguish possible problems from verified "
    "AI classifications and seek local extension advice for severe or spreading symptoms."
)

PLAYBOOKS: dict[str, RescuePlaybookResponse] = {
    "overwatering_underwatering": RescuePlaybookResponse(
        problem_key="overwatering_underwatering",
        title="Overwatering & Underwatering Recovery",
        summary="Distinguish saturated root hypoxia from acute soil dehydration before adjusting water.",
        possible_causes=[
            "Watering on a rigid fixed schedule regardless of humidity, pot size, or light",
            "Blocked drainage holes or compacted peat-heavy soil retaining stagnant water",
            "Hydrophobic dried soil causing water to run straight down the pot edge without soaking roots",
        ],
        immediate_steps=[
            "Check soil 5 cm deep: if soggy, empty the saucer immediately and lift pot onto airflow; if bone-dry and pulling from pot edges, bottom-soak for 20 minutes",
            "Inspect drainage holes to make sure water exits freely",
        ],
        short_term_plan=[
            "Wait until the upper root zone dries appropriately for the species before the next watering",
            "Gently aerate compacted topsoil with a wooden skewer without tearing roots",
        ],
        long_term_prevention=[
            "Match pot size and substrate porosity to species drainage needs",
            "Use soil touch checks and weather context rather than fixed calendar intervals",
        ],
        follow_up_schedule=[
            RescueFollowUpTemplate(
                task_type="soil_inspection",
                title="Re-check rootzone moisture balance",
                days_ahead=2,
                recurrence_unit="daily",
                recurrence_interval=3,
                rationale="Verify moisture equilibrium before resuming regular watering.",
            ),
            RescueFollowUpTemplate(
                task_type="watering",
                title="Calibrated recovery watering check",
                days_ahead=5,
                recurrence_unit="weekly",
                recurrence_interval=1,
                rationale="Resume watering only if upper soil layer has dried safely.",
            ),
        ],
        uncertainty_disclaimer=_DISCLAIMER,
    ),
    "root_rot": RescuePlaybookResponse(
        problem_key="root_rot",
        title="Root Rot Rescue",
        summary="Act quickly when mushy, dark, foul-smelling roots and yellowing limp stems appear.",
        possible_causes=[
            "Chronic waterlogging depriving roots of oxygen",
            "Opportunistic oomycetes or fungi (Pythium, Phytophthora, Fusarium) colonizing stressed roots",
            "Oversized pot holding excessive wet substrate volume",
        ],
        immediate_steps=[
            "Unpot the plant gently and shake off wet, sour-smelling soil",
            "Using alcohol-sterilized shears, trim away all black, mushy, or stringy rotting roots back to firm pale tissue",
            "Trim back 20–30% of severely wilted foliage to balance lost root capacity",
        ],
        short_term_plan=[
            "Repot into a clean pot with drainage holes using fresh, chunky, well-draining potting mix",
            "Wait 3–5 days before watering lightly unless substrate is bone-dry",
            "Place in bright indirect light (avoid scorching direct sun while roots recover)",
        ],
        long_term_prevention=[
            "Never leave pots standing in saucers of runoff water",
            "Choose breathable terracotta or gritty bark/perlite mixes for sensitive roots",
        ],
        follow_up_schedule=[
            RescueFollowUpTemplate(
                task_type="soil_inspection",
                title="Check repotted substrate drainage & smell",
                days_ahead=3,
                recurrence_unit="daily",
                recurrence_interval=4,
                rationale="Ensure new potting mix is drying cleanly without recurring sogginess.",
            ),
            RescueFollowUpTemplate(
                task_type="pruning",
                title="Remove any secondary collapsing leaves",
                days_ahead=7,
                recurrence_unit="weekly",
                recurrence_interval=1,
                rationale="Keep decaying tissue away from the crown during recovery.",
            ),
        ],
        uncertainty_disclaimer=_DISCLAIMER,
    ),
    "yellowing_leaves": RescuePlaybookResponse(
        problem_key="yellowing_leaves",
        title="Yellowing Leaves (Chlorosis) Triage",
        summary="Evaluate moisture stress, light deprivation, and mobile nutrient shortages systematically.",
        possible_causes=[
            "Excess soil moisture or poor drainage suffocating fine feeder roots",
            "Sudden drop in light intensity after moving a plant indoors",
            "Nitrogen, magnesium, or iron deficiency in depleted potting soil",
            "Natural senescence of the oldest lowest leaves",
        ],
        immediate_steps=[
            "Check soil moisture depth and drainage before assuming thirst",
            "Note whether yellowing starts on oldest lower leaves (often moisture/nitrogen) or newest leaves (often iron/pH or root issue)",
        ],
        short_term_plan=[
            "Move to brighter indirect light if lower leaves are paling indoors",
            "Remove fully yellow leaves cleanly so energy redirects to healthy shoots",
        ],
        long_term_prevention=[
            "Refresh depleted container soil annually and feed lightly during active spring/summer growth",
        ],
        follow_up_schedule=[
            RescueFollowUpTemplate(
                task_type="sunlight_check",
                title="Audit light angle & leaf color progress",
                days_ahead=3,
                recurrence_unit="weekly",
                recurrence_interval=1,
                rationale="Confirm yellowing is not advancing upward onto new growth.",
            ),
            RescueFollowUpTemplate(
                task_type="soil_inspection",
                title="Soil moisture & pH drainage audit",
                days_ahead=2,
                recurrence_unit="none",
                recurrence_interval=1,
                rationale="Rule out soggy roots before applying any fertilizer.",
            ),
        ],
        uncertainty_disclaimer=_DISCLAIMER,
    ),
    "brown_leaf_tips": RescuePlaybookResponse(
        problem_key="brown_leaf_tips",
        title="Brown Leaf Tips & Crispy Margins",
        summary="Address dry air, dissolved mineral salt buildup, and inconsistent hydration.",
        possible_causes=[
            "Low indoor humidity near heaters, air conditioners, or dry winter air",
            "Accumulated fertilizer salts or hard tap-water minerals burning delicate leaf tips",
            "Irregular swings between bone-dry soil and sudden soaking",
        ],
        immediate_steps=[
            "Flush the pot thoroughly with filtered or rainwater to leach excess soluble salts (only if pot drains freely)",
            "Move plant away from heating vents or AC drafts",
        ],
        short_term_plan=[
            "Trim only the brown dead tips cleanly along the leaf's natural curve without cutting into green tissue",
            "Group humidity-loving plants or place on a ventilated pebble tray",
        ],
        long_term_prevention=[
            "Dilute liquid fertilizer to half-strength and flush soil every 2–3 months",
        ],
        follow_up_schedule=[
            RescueFollowUpTemplate(
                task_type="leaf_cleaning",
                title="Inspect new leaf tips & wipe dust",
                days_ahead=7,
                recurrence_unit="weekly",
                recurrence_interval=2,
                rationale="Track whether newly emerging leaves stay free of tip burn.",
            ),
        ],
        uncertainty_disclaimer=_DISCLAIMER,
    ),
    "sunburn": RescuePlaybookResponse(
        problem_key="sunburn",
        title="Sunburn & Heat Scorch Recovery",
        summary="Stabilize bleached or crisp sun-scalded foliage after sudden intense UV exposure.",
        possible_causes=[
            "Moving a shade-acclimated indoor plant straight into intense midday sun",
            "Hot window glass magnifying afternoon heat against touching leaves",
        ],
        immediate_steps=[
            "Move the plant back from harsh midday sun into bright filtered or indirect light",
            "Check soil moisture and water gently if pot has dried rapidly in heat",
        ],
        short_term_plan=[
            "Leave partially green sunburned leaves attached until new growth emerges—they still photosynthesize",
            "Hold off on fertilizing until heat stress subsides",
        ],
        long_term_prevention=[
            "Acclimate plants gradually over 10–14 days when transitioning outdoors for summer",
        ],
        follow_up_schedule=[
            RescueFollowUpTemplate(
                task_type="sunlight_check",
                title="Verify midday shade protection",
                days_ahead=2,
                recurrence_unit="weekly",
                recurrence_interval=1,
                rationale="Confirm scorching has stopped under filtered exposure.",
            ),
        ],
        uncertainty_disclaimer=_DISCLAIMER,
    ),
    "nutrient_deficiencies": RescuePlaybookResponse(
        problem_key="nutrient_deficiencies",
        title="Nutrient Deficiency Correction",
        summary="Replenish depleted container nutrients safely without causing fertilizer root burn.",
        possible_causes=[
            "Exhausted potting mix over 6–12+ months without feeding",
            "Extreme soil pH locking out trace minerals like iron or magnesium",
            "Frequent heavy watering leaching soluble nitrogen",
        ],
        immediate_steps=[
            "Verify roots are healthy and soil is slightly damp—never fertilize bone-dry or waterlogged roots",
        ],
        short_term_plan=[
            "Apply a balanced, half-strength liquid fertilizer during active growth",
            "Top-dress with fresh worm castings or compost if repotting isn't due yet",
        ],
        long_term_prevention=[
            "Feed lightly monthly in spring/summer and pause during winter dormancy",
        ],
        follow_up_schedule=[
            RescueFollowUpTemplate(
                task_type="fertilizing",
                title="Follow-up half-strength nutrient feed",
                days_ahead=14,
                recurrence_unit="monthly",
                recurrence_interval=1,
                rationale="Support new leaf green-up safely without salt buildup.",
            ),
        ],
        uncertainty_disclaimer=_DISCLAIMER,
    ),
    "pest_infestations": RescuePlaybookResponse(
        problem_key="pest_infestations",
        title="Pest Infestation Containment",
        summary="Interrupt life cycles of spider mites, aphids, mealybugs, thrips, or fungus gnats.",
        possible_causes=[
            "Newly acquired unquarantined plants introducing sap-feeding pests",
            "Hot dry indoor air favoring spider mites or damp topsoil favoring fungus gnats",
        ],
        immediate_steps=[
            "Quarantine the affected plant at least 2 meters away from other plants immediately",
            "Rinse foliage undersides and stems thoroughly with lukewarm water or wipe visible pests with mild soapy water",
        ],
        short_term_plan=[
            "Apply horticultural insecticidal soap or cold-pressed neem oil evenly to leaf undersides every 5–7 days for 3 cycles to catch hatching eggs",
            "Inspect neighboring plants within 2 meters",
        ],
        long_term_prevention=[
            "Quarantine new plants for 14 days and perform biweekly underside inspections",
        ],
        follow_up_schedule=[
            RescueFollowUpTemplate(
                task_type="pest_inspection",
                title="Repeat underside pest inspection & wash",
                days_ahead=3,
                recurrence_unit="daily",
                recurrence_interval=4,
                rationale="Break egg-to-adult pest reproduction cycles.",
            ),
            RescueFollowUpTemplate(
                task_type="leaf_cleaning",
                title="Wipe leaves clean after treatment cycle",
                days_ahead=7,
                recurrence_unit="weekly",
                recurrence_interval=1,
                rationale="Keep stomata clean and inspect for lingering nymphs.",
            ),
        ],
        uncertainty_disclaimer=_DISCLAIMER,
    ),
    "fungal_infections": RescuePlaybookResponse(
        problem_key="fungal_infections",
        title="Fungal & Leaf Spot Containment",
        summary="Slow spore spread on foliage caused by stagnant humidity and wet leaf surfaces.",
        possible_causes=[
            "Water sitting on leaves overnight or frequent misting in cool, unventilated air",
            "Soil splash transferring spores onto lower foliage",
        ],
        immediate_steps=[
            "Isolate the plant and remove heavily spotted leaves using sterilized shears (dispose in trash, not compost)",
            "Stop misting immediately and water strictly at soil level in the morning",
        ],
        short_term_plan=[
            "Improve air movement around the canopy without freezing drafts",
            "Clean surrounding shelf surfaces and saucers with mild soap",
        ],
        long_term_prevention=[
            "Maintain spacing between pots and keep foliage dry",
        ],
        follow_up_schedule=[
            RescueFollowUpTemplate(
                task_type="pest_inspection",
                title="Check for new leaf spots or mold spread",
                days_ahead=3,
                recurrence_unit="daily",
                recurrence_interval=3,
                rationale="Verify containment on healthy upper leaves.",
            ),
            RescueFollowUpTemplate(
                task_type="seasonal_maintenance",
                title="Review airflow and pot spacing",
                days_ahead=10,
                recurrence_unit="monthly",
                recurrence_interval=1,
                rationale="Maintain dry canopy ventilation.",
            ),
        ],
        uncertainty_disclaimer=_DISCLAIMER,
    ),
}


def list_rescue_playbooks() -> list[RescuePlaybookResponse]:
    return list(PLAYBOOKS.values())


def get_rescue_playbook(problem_key: str) -> RescuePlaybookResponse:
    playbook = PLAYBOOKS.get(problem_key)
    if playbook is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Rescue playbook not found."
        )
    return playbook


def serialize_rescue_plan(plan: RescuePlan, plant_name: str) -> RescuePlanResponse:
    playbook = get_rescue_playbook(plan.problem_key)
    completed = json.loads(plan.completed_steps_json or "[]")
    return RescuePlanResponse(
        id=plan.id,
        plant_id=plan.plant_id,
        plant_name=plant_name,
        linked_scan_id=plan.linked_scan_id,
        problem_key=plan.problem_key,
        playbook=playbook,
        status=plan.status,
        completed_steps=[int(i) for i in completed],
        observations=plan.observations,
        reminders_created_count=plan.reminders_created_count,
        created_at=plan.created_at,
        updated_at=plan.updated_at,
    )


async def create_rescue_plan(
    db: AsyncSession, user: User, payload: RescuePlanCreateRequest
) -> RescuePlanResponse:
    plant = await get_owned_plant(db, user.id, payload.plant_id)
    get_rescue_playbook(payload.problem_key)

    plan = RescuePlan(
        user_id=user.id,
        plant_id=plant.id,
        linked_scan_id=payload.linked_scan_id,
        problem_key=payload.problem_key,
        status="active",
        completed_steps_json="[]",
        observations=(payload.observations or "").strip() or None,
    )
    db.add(plan)
    await db.commit()
    await db.refresh(plan)
    return serialize_rescue_plan(plan, plant.name)


async def list_user_rescue_plans(
    db: AsyncSession, user_id: int, *, plant_id: int | None = None
) -> list[RescuePlanResponse]:
    stmt = (
        select(RescuePlan, Plant.name)
        .join(Plant, RescuePlan.plant_id == Plant.id)
        .where(RescuePlan.user_id == user_id, Plant.user_id == user_id)
        .order_by(desc(RescuePlan.updated_at))
    )
    if plant_id is not None:
        stmt = stmt.where(RescuePlan.plant_id == plant_id)

    rows = (await db.execute(stmt)).all()
    return [serialize_rescue_plan(plan, plant_name) for plan, plant_name in rows]


async def update_rescue_plan(
    db: AsyncSession, user: User, plan_id: int, payload: RescuePlanUpdateRequest
) -> RescuePlanResponse:
    row = (
        await db.execute(
            select(RescuePlan, Plant.name)
            .join(Plant, RescuePlan.plant_id == Plant.id)
            .where(
                RescuePlan.id == plan_id,
                RescuePlan.user_id == user.id,
                Plant.user_id == user.id,
            )
        )
    ).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Rescue plan not found."
        )
    plan, plant_name = row

    if payload.status is not None:
        plan.status = payload.status
    if payload.completed_steps is not None:
        plan.completed_steps_json = json.dumps(sorted(set(payload.completed_steps)))
    if payload.observations is not None:
        plan.observations = payload.observations.strip() or None

    await db.commit()
    await db.refresh(plan)
    return serialize_rescue_plan(plan, plant_name)


async def convert_rescue_plan_to_reminders(
    db: AsyncSession, user: User, plan_id: int
) -> ConvertRescueRemindersResult:
    row = (
        await db.execute(
            select(RescuePlan, Plant)
            .join(Plant, RescuePlan.plant_id == Plant.id)
            .where(
                RescuePlan.id == plan_id,
                RescuePlan.user_id == user.id,
                Plant.user_id == user.id,
            )
        )
    ).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Rescue plan not found."
        )
    plan, plant = row
    playbook = get_rescue_playbook(plan.problem_key)
    tz_name = (user.profile.timezone if user.profile else "UTC") or "UTC"
    now = utc_now()

    created_tasks: list[CareTask] = []
    for tpl in playbook.follow_up_schedule:
        task = CareTask(
            plant_id=plant.id,
            user_id=user.id,
            task_type=tpl.task_type,
            title=f"{tpl.title} ({plant.name})",
            notes=tpl.rationale,
            due_at=now + timedelta(days=tpl.days_ahead),
            recurrence_unit=tpl.recurrence_unit,
            recurrence_interval=tpl.recurrence_interval,
            recurrence_days=compute_legacy_recurrence_days(
                tpl.recurrence_unit, tpl.recurrence_interval
            ),
            task_timezone=tz_name,
            is_adaptive=True,
            condition_note=f"Rescue Mode: {playbook.title}",
        )
        db.add(task)
        created_tasks.append(task)

    plan.reminders_created_count += len(created_tasks)
    await db.commit()
    await db.refresh(plan)
    for t in created_tasks:
        await db.refresh(t)

    return ConvertRescueRemindersResult(
        plan=serialize_rescue_plan(plan, plant.name),
        created_tasks=[serialize_care_task(t, plant.name) for t in created_tasks],
    )
