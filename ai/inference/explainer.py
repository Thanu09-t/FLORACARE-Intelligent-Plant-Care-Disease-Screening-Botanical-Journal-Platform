"""Separate botanical explanation layer strictly bounded by classifier evidence.

Translates verified classifier predictions into plain-language guidance.
Cannot invent diseases, cannot fabricate confidence values, and cannot override
uncertain or unsuitable image outcomes.
"""

import json
from pathlib import Path

_KNOWLEDGE_PATH = Path(__file__).resolve().parents[1] / "configs" / "disease_knowledge.json"


def _load_knowledge() -> dict:
    if _KNOWLEDGE_PATH.exists():
        return json.loads(_KNOWLEDGE_PATH.read_text(encoding="utf-8"))
    return {"classes": {}, "category_defaults": {}}


def parse_class_label(raw_label: str) -> tuple[str | None, str, str]:
    """Parse labels like 'Tomato___Early_blight' into (plant_name, problem_name, category)."""
    cleaned = raw_label.strip()
    if "___" in cleaned:
        plant_part, problem_part = cleaned.split("___", maxsplit=1)
        plant_name = plant_part.replace("_", " ").replace(",", ", ").strip()
    else:
        plant_name = None
        problem_part = cleaned

    problem_pretty = problem_part.replace("_", " ").strip()
    lower = problem_pretty.lower()

    if lower == "healthy":
        category = "healthy"
    elif any(w in lower for w in ("virus", "mosaic", "curl")):
        category = "viral"
    elif "bacterial" in lower:
        category = "bacterial"
    elif any(w in lower for w in ("mite", "pest", "scorch")):
        category = "pest_or_visible_problem"
    elif any(
        w in lower
        for w in ("blight", "scab", "rot", "rust", "mildew", "mold", "spot")
    ):
        category = "fungal"
    else:
        category = "pest_or_visible_problem"

    return plant_name, problem_pretty, category


def _build_default_care_recommendations(
    category: str = "unknown",
    quality_metrics: dict | None = None,
) -> dict[str, str]:
    qm = quality_metrics or {}
    yellow_pct = float(qm.get("yellow_chlorosis_ratio", 0.0) or 0.0) * 100.0
    brown_pct = float(qm.get("brown_necrosis_ratio", 0.0) or 0.0) * 100.0

    watering = (
        "Check the top 3–5 cm of potting mix with your finger before watering. "
        "Water slowly at the soil surface when dry and empty saucer runoff after 15 minutes."
    )
    if brown_pct >= 25.0:
        watering = (
            "Check soil moisture 3–5 cm deep and verify root hydration before adding water. "
            "Brown or crispy leaf tissue can reflect underwatering, dry indoor air, root stress, or salt buildup."
        )
    elif yellow_pct >= 25.0:
        watering = (
            "Check whether the potting mix is overly wet 3–5 cm down before watering again—yellowing frequently accompanies overwatering or poor drainage."
        )

    cat_l = (category or "").lower()
    if cat_l in {"fungal", "bacterial", "oomycete"}:
        watering = (
            "Water directly at the soil base in the morning so leaves dry quickly; avoid wetting foliage or leaving standing water in trays."
        )

    return {
        "watering": watering,
        "sunlight": "Provide bright, filtered light suited to the plant's species and shield stressed leaves from harsh midday glare.",
        "soil": "Keep roots in a breathable, well-draining potting mix inside a container with unobstructed drainage holes.",
        "fertilizer": "Pause concentrated fertilizing while foliage shows active damage or wilting; resume diluted feeding once new growth stabilizes.",
        "other": "Check leaf undersides weekly, ensure gentle air circulation, and separate any plant showing spreading spots.",
    }


def _build_what_to_avoid(outcome_status: str, category: str, quality_metrics: dict | None = None) -> list[str]:
    if outcome_status == "unsuitable_image":
        return [
            "Avoid uploading blurry, dim, or heavily shadowed photos.",
            "Avoid wide room shots where the target leaf covers only a small corner.",
            "Do not apply treatments before capturing a sharp close-up.",
        ]

    qm = quality_metrics or {}
    yellow_pct = float(qm.get("yellow_chlorosis_ratio", 0.0) or 0.0) * 100.0
    brown_pct = float(qm.get("brown_necrosis_ratio", 0.0) or 0.0) * 100.0
    cat_l = (category or "").lower()

    if cat_l == "healthy":
        return [
            "Avoid watering on a rigid calendar date without feeling soil dampness first.",
            "Avoid sudden relocation into harsh midday direct sun.",
        ]
    if cat_l in {"fungal", "bacterial", "oomycete"}:
        return [
            "Avoid misting or overhead watering on infected foliage.",
            "Avoid overcrowding damp leaves in stagnant, poorly ventilated corners.",
            "Avoid reusing uncleaned pruning blades across neighboring plants.",
        ]
    if cat_l == "viral":
        return [
            "Avoid propagating cuttings from symptomatic stems.",
            "Avoid handling healthy plants directly after touching infected sap without washing hands.",
        ]

    items = [
        "Avoid fertilizing or applying harsh home-remedy sprays to a visibly stressed plant without identifying the cause.",
        "Avoid soaking waterlogged potting mix when root drainage is uncertain.",
    ]
    if brown_pct >= 25.0:
        items.append("Avoid misting crisp spots in cold or stagnant evening air; focus on gentle hydration and steady indirect light.")
    elif yellow_pct >= 25.0:
        items.append("Avoid extra watering until the upper 3–5 cm of soil feels distinctly dry.")
    return items


def _build_suggested_reminders(
    outcome_status: str,
    category: str,
    plant_name: str | None,
    quality_metrics: dict | None = None,
) -> list[dict]:
    if outcome_status == "unsuitable_image":
        return []

    label_suffix = f" ({plant_name})" if plant_name else ""
    qm = quality_metrics or {}
    yellow_pct = float(qm.get("yellow_chlorosis_ratio", 0.0) or 0.0) * 100.0
    brown_pct = float(qm.get("brown_necrosis_ratio", 0.0) or 0.0) * 100.0
    cat_l = (category or "").lower()

    if outcome_status == "diagnosed":
        if cat_l == "healthy":
            return [
                {
                    "task_type": "inspection",
                    "title": f"Routine leaf & underside check{label_suffix}",
                    "reason": "Foliage appears healthy; keep up bi-weekly checks for pests or dryness.",
                    "due_in_days": 7,
                    "recurrence_unit": "weekly",
                    "recurrence_interval": 2,
                    "notes": "Inspect upper and lower leaf surfaces during normal care.",
                }
            ]

        reminders = [
            {
                "task_type": "inspection",
                "title": f"Monitor affected leaves & spot spread{label_suffix}",
                "reason": "Check whether lesions stabilize or expand after adjusting moisture and airflow.",
                "due_in_days": 2,
                "recurrence_unit": "custom_days",
                "recurrence_interval": 3,
                "notes": "Compare new margins with this scan and water strictly at soil level.",
            }
        ]
        if cat_l in {"fungal", "bacterial", "oomycete"}:
            reminders.append(
                {
                    "task_type": "pruning",
                    "title": f"Inspect & trim dead/spotted foliage{label_suffix}",
                    "reason": "Carefully removing dying tissue improves airflow around healthy growth.",
                    "due_in_days": 1,
                    "recurrence_unit": "none",
                    "recurrence_interval": 1,
                    "notes": "Use sanitized shears and clean blades afterward.",
                }
            )
        reminders.append(
            {
                "task_type": "inspection",
                "title": f"Follow-up Plant Doctor photo check{label_suffix}",
                "reason": "Re-photograph the same area after 5 days to track recovery.",
                "due_in_days": 5,
                "recurrence_unit": "none",
                "recurrence_interval": 1,
                "notes": "Upload a sharp photo in daylight to compare leaf condition.",
            }
        )
        return reminders

    # model_not_trained or uncertain: safe observation / soil-check reminders only
    reminders = []
    if brown_pct >= 25.0:
        reminders.append(
            {
                "task_type": "soil_inspection",
                "title": f"Check soil moisture & hydration{label_suffix}",
                "reason": "Measured brown or dried foliage tones warrant checking topsoil and deeper dampness before watering.",
                "due_in_days": 1,
                "recurrence_unit": "none",
                "recurrence_interval": 1,
                "notes": "Feel top 3–5 cm of soil before watering; hydrate thoroughly only if dry.",
            }
        )
    elif yellow_pct >= 25.0:
        reminders.append(
            {
                "task_type": "pest_inspection",
                "title": f"Check drainage, moisture & leaf undersides{label_suffix}",
                "reason": "Measured yellow leaf tones suggest verifying pot drainage, watering balance, and subtle pests.",
                "due_in_days": 1,
                "recurrence_unit": "none",
                "recurrence_interval": 1,
                "notes": "Confirm unobstructed drainage holes and check below leaves.",
            }
        )

    reminders.append(
        {
            "task_type": "inspection",
            "title": f"Follow-up visual observation{label_suffix}",
            "reason": "Track whether leaf texture, color, or wilting changes over the next few days.",
            "due_in_days": 4,
            "recurrence_unit": "none",
            "recurrence_interval": 1,
            "notes": "Re-check new shoots and upload a new photo in Plant Profile if symptoms evolve.",
        }
    )
    return reminders


def build_plain_language_explanation(
    *,
    outcome_status: str,
    predicted_label: str | None,
    calibrated_confidence: float | None,
    alternatives: list[dict],
    uncertainty_reasons: list[str],
    quality_feedback: list[str],
    quality_metrics: dict | None = None,
) -> dict:
    """Translate classifier outcome into structured report fields without overriding predictions."""
    knowledge = _load_knowledge()
    class_entries = knowledge.get("classes", {})
    category_defaults = knowledge.get("category_defaults", {})
    qm = quality_metrics or {}
    green_pct = round(float(qm.get("healthy_green_ratio", 0.0) or 0.0) * 100.0, 1)
    yellow_pct = round(float(qm.get("yellow_chlorosis_ratio", 0.0) or 0.0) * 100.0, 1)
    brown_pct = round(float(qm.get("brown_necrosis_ratio", 0.0) or 0.0) * 100.0, 1)
    foliage_pct = round(float(qm.get("foliage_ratio", 0.0) or 0.0) * 100.0, 1)

    if outcome_status == "unsuitable_image":
        return {
            "identified_plant": None,
            "health_status_label": "Unable to Identify",
            "severity_level": "Unable to determine",
            "issue_domain": "Photo clarity, exposure, or framing",
            "most_likely_problem": "Image Unsuitable for Diagnosis",
            "disease_category": "unsuitable_image",
            "symptoms": [],
            "possible_causes": quality_feedback,
            "recommended_solutions": [
                "Retake the photograph in soft, indirect natural daylight.",
                "Hold the camera steady and focus directly on a single symptomatic leaf.",
            ],
            "what_to_avoid": _build_what_to_avoid("unsuitable_image", "unsuitable_image", qm),
            "recheck_window": "Retake and upload a clear photo now before making care changes.",
            "care_recommendations": _build_default_care_recommendations("unsuitable_image", qm),
            "suggested_reminders": [],
            "preventive_measures": [
                "Avoid blurry motion, heavy shadows, or photographing distant backgrounds."
            ],
            "when_to_seek_expert": "If you cannot capture a clear photograph and plant decline continues, bring a leaf sample to a campus botany lab or local nursery.",
            "plain_summary": (
                "No disease prediction was forced because the uploaded photograph failed image quality checks: "
                + " ".join(quality_feedback)
            ),
        }

    if outcome_status == "model_not_trained":
        visual_stress = (brown_pct >= 25.0) or ((yellow_pct + brown_pct) >= 38.0)
        measured_notes: list[str] = []
        if foliage_pct > 0:
            measured_notes.append(
                f"Measured foliage framing: {foliage_pct}% of the frame contains leaf-toned pixels "
                f"(approx. {green_pct}% healthy green, {yellow_pct}% yellowing, {brown_pct}% brown/dry tissue)."
            )
        if brown_pct >= 25.0:
            measured_notes.append(
                "A substantial share of detected leaf tissue appears brown or dried, which commonly accompanies underwatering, dry indoor air, sun scorch, or older leaf senescence."
            )
        elif yellow_pct >= 25.0:
            measured_notes.append(
                "A notable yellowing (chlorotic) tone was measured, which is frequently associated with watering imbalance, soggy drainage, light mismatch, or mild nutrient stress."
            )
        elif green_pct >= 70.0:
            measured_notes.append(
                "Most detected leaf tissue in this photo shows uniform green coloration, though hidden spots or pest issues require trained classifier inspection."
            )
        if not measured_notes:
            measured_notes.append(
                "The photograph passed basic clarity and exposure checks, while automated pathogen identification could not run."
            )

        status_lbl = "Needs Attention" if visual_stress else "Unable to Identify"
        prob_lbl = (
            "Visual Foliage Stress Signals — Unable to Identify Specific Disease (Trained Model Offline)"
            if visual_stress
            else "Automated Disease Screening Unavailable — Unable to Identify Specific Condition"
        )
        domain_lbl = (
            "Visual yellowing/browning cues (moisture, light, or nutrient check advised; pathogen unconfirmed)"
            if visual_stress
            else "Automated disease classifier weights not yet loaded"
        )
        return {
            "identified_plant": None,
            "health_status_label": status_lbl,
            "severity_level": "Unable to determine",
            "issue_domain": domain_lbl,
            "most_likely_problem": prob_lbl,
            "disease_category": "model_not_trained",
            "symptoms": measured_notes,
            "possible_causes": [
                "Trained plant disease classification weights are not yet loaded on this server, so FLORACARE cannot confirm fungal, bacterial, viral, or pest diagnoses from this photo alone.",
                *(
                    ["Observed browning or yellowing may reflect watering imbalance, drainage trouble, sunlight intensity, nutrient shifts, or stress."]
                    if visual_stress
                    else ["Continue physical soil and underside leaf inspection while automated classification weights are not yet active."]
                ),
            ],
            "recommended_solutions": [
                "Inspect the top 3–5 cm of soil moisture with your finger before deciding whether to water.",
                "Check upper and lower leaf surfaces closely in natural light for webbing, tiny insects, powdery residue, or mushy spots.",
                "Monitor whether affected areas expand over the next 3–4 days and log an update in My Garden.",
            ],
            "what_to_avoid": _build_what_to_avoid("model_not_trained", "model_not_trained", qm),
            "recheck_window": "Check soil and leaves in 3–4 days (or sooner if wilting worsens).",
            "care_recommendations": _build_default_care_recommendations("model_not_trained", qm),
            "suggested_reminders": _build_suggested_reminders("model_not_trained", "model_not_trained", None, qm),
            "preventive_measures": [
                "Water at the soil line in the morning, verify container drainage holes, and isolate plants with spreading spots."
            ],
            "when_to_seek_expert": "Consult a horticulturist or local agricultural extension office if spots spread rapidly across leaves.",
            "plain_summary": (
                f"Your photograph passed sharpness and lighting checks ({foliage_pct}% leaf area; ~{green_pct}% green, ~{yellow_pct}% yellowing, ~{brown_pct}% brown/dry). "
                "Because the trained AI disease model is not yet integrated/loaded in this environment, FLORACARE does not guess or claim a specific disease—use soil and underside checks below."
            ),
        }

    if outcome_status == "uncertain" or not predicted_label:
        alt_text = (
            ", ".join(
                f"{a['problem']} ({round(a['confidence'] * 100, 1)}%)"
                for a in alternatives[:3]
            )
            if alternatives
            else "no confident candidate match"
        )
        return {
            "identified_plant": None,
            "health_status_label": "Unable to Identify",
            "severity_level": "Unable to determine",
            "issue_domain": "Low model confidence — visual ambiguity",
            "most_likely_problem": "Uncertain — Unable to confidently identify the condition.",
            "disease_category": "uncertain",
            "symptoms": [
                "Visual features did not match any single condition with enough certainty.",
                *(
                    [f"Measured foliage tones: ~{green_pct}% green, ~{yellow_pct}% yellowing, ~{brown_pct}% brown/dry."]
                    if foliage_pct > 0
                    else []
                ),
            ],
            "possible_causes": uncertainty_reasons
            or [
                "The plant variety or leaf condition may sit outside recognized profiles, or lighting/angle made details unclear."
            ],
            "recommended_solutions": [
                "Capture a closer, evenly lit photo of both upper and lower leaf surfaces against a plain background.",
                "Monitor whether spots expand, form rings, or show pests over the next 48 hours.",
            ],
            "what_to_avoid": _build_what_to_avoid("uncertain", "uncertain", qm),
            "recheck_window": "Recheck with a closer daylight photograph within 48 hours.",
            "care_recommendations": _build_default_care_recommendations("uncertain", qm),
            "suggested_reminders": _build_suggested_reminders("uncertain", "uncertain", None, qm),
            "preventive_measures": [
                "Keep the specimen separated from neighboring plants until symptoms clarify.",
                "Water at the soil base rather than wetting leaves.",
            ],
            "when_to_seek_expert": "Because model confidence was below safety thresholds, consult a botanist, campus horticulture lab, or local nursery if symptoms worsen.",
            "plain_summary": (
                f"Unable to confidently identify the condition ({'; '.join(uncertainty_reasons) or 'out-of-distribution or ambiguous leaf pattern'}). "
                f"Tentative model candidates: {alt_text}."
            ),
        }

    # Verified "diagnosed" classification grounded in classifier output
    parsed_plant, parsed_problem, parsed_category = parse_class_label(predicted_label)
    entry = class_entries.get(predicted_label)

    if entry:
        plant_name = entry.get("plant") or parsed_plant
        problem_name = entry.get("problem") or parsed_problem
        category = entry.get("category") or parsed_category
        symptoms = list(entry.get("symptoms", []))
        causes = list(entry.get("causes", []))
        solutions = list(entry.get("solutions", []))
        prevention = list(entry.get("prevention", []))
        expert = entry.get("expert_trigger") or ""
    else:
        plant_name = parsed_plant
        problem_name = parsed_problem
        category = parsed_category
        defaults = category_defaults.get(category, category_defaults.get("pest_or_visible_problem", {}))
        symptoms = list(defaults.get("symptoms", []))
        causes = list(defaults.get("causes", []))
        solutions = list(defaults.get("solutions", []))
        prevention = list(defaults.get("prevention", []))
        expert = defaults.get("expert_trigger", "Consult a local horticulturist if symptoms spread.")

    pct = round((calibrated_confidence or 0.0) * 100, 1)
    is_healthy = category == "healthy" or "healthy" in predicted_label.lower()
    if is_healthy:
        health_status_label = "Healthy"
        severity_level = "Low"
        issue_domain = "Healthy foliage"
        recheck_window = "Routine check during your next scheduled watering in 7 days."
        plain_summary = (
            f"The classifier found healthy foliar patterns{f' for {plant_name}' if plant_name else ''} "
            f"(calibrated estimate: {pct}%). Continue regular moisture, light, and underside checks."
        )
    else:
        health_status_label = "Possible Disease"
        stress_pct = yellow_pct + brown_pct
        if ((calibrated_confidence or 0.0) >= 0.85 and stress_pct >= 32.0) or (
            category in {"viral", "bacterial"} and (calibrated_confidence or 0.0) >= 0.85
        ):
            severity_level = "High"
        elif stress_pct > 0 and stress_pct < 12.0 and (calibrated_confidence or 0.0) < 0.72:
            severity_level = "Low"
        else:
            severity_level = "Moderate"

        domain_map = {
            "fungal": "Possible fungal leaf disease",
            "bacterial": "Possible bacterial infection",
            "viral": "Possible viral disease / sap vector",
            "oomycete": "Possible water-mold / blight infection",
            "nutrient_or_abiotic": "Watering, sunlight, or nutrient stress",
            "pest_or_visible_problem": "Pest activity or foliar disorder",
        }
        issue_domain = domain_map.get(category, "Visible leaf disorder")
        recheck_window = "Check affected leaves every 2–3 days and take a follow-up photo in 5 days."
        plain_summary = (
            f"Visual patterns most closely match {problem_name}"
            f"{f' on {plant_name}' if plant_name else ''} ({category.replace('_', ' ')}, calibrated estimate: {pct}%). "
            f"Verify symptoms against the checklist below before applying treatments."
        )

    return {
        "identified_plant": plant_name,
        "health_status_label": health_status_label,
        "severity_level": severity_level,
        "issue_domain": issue_domain,
        "most_likely_problem": problem_name,
        "disease_category": category,
        "symptoms": symptoms,
        "possible_causes": causes,
        "recommended_solutions": solutions,
        "what_to_avoid": _build_what_to_avoid("diagnosed", category, qm),
        "recheck_window": recheck_window,
        "care_recommendations": _build_default_care_recommendations(category, qm),
        "suggested_reminders": _build_suggested_reminders("diagnosed", category, plant_name, qm),
        "preventive_measures": prevention,
        "when_to_seek_expert": expert,
        "plain_summary": plain_summary,
    }
