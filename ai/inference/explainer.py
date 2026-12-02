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


def build_plain_language_explanation(
    *,
    outcome_status: str,
    predicted_label: str | None,
    calibrated_confidence: float | None,
    alternatives: list[dict],
    uncertainty_reasons: list[str],
    quality_feedback: list[str],
) -> dict:
    """Translate classifier outcome into structured report fields without overriding predictions."""
    knowledge = _load_knowledge()
    class_entries = knowledge.get("classes", {})
    category_defaults = knowledge.get("category_defaults", {})

    if outcome_status == "unsuitable_image":
        return {
            "identified_plant": None,
            "most_likely_problem": "Image Unsuitable for Diagnosis",
            "disease_category": "unsuitable_image",
            "symptoms": [],
            "possible_causes": quality_feedback,
            "recommended_solutions": [
                "Retake the photograph in soft, indirect natural daylight.",
                "Hold the camera steady and focus directly on a single symptomatic leaf.",
            ],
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
        return {
            "identified_plant": None,
            "most_likely_problem": "Automated Disease Screening Unavailable",
            "disease_category": "model_not_trained",
            "symptoms": [],
            "possible_causes": [
                "Automated leaf disease recognition is not yet active in this workspace."
            ],
            "recommended_solutions": [
                "Your leaf photograph passed clarity and lighting checks. You can log visual symptoms in Plant Rescue Mode or record a Manual Health Check on your plant profile.",
                "If leaf spots, wilting, or pests continue spreading, consult a campus botany lab or local nursery.",
            ],
            "preventive_measures": [
                "Isolate affected leaves, water at the soil line rather than over foliage, and monitor progress over the next 3–5 days."
            ],
            "when_to_seek_expert": "Consult a horticulturist or local agricultural extension office if spots spread rapidly across leaves.",
            "plain_summary": (
                "Your photograph passed image quality inspection, and automated disease screening is "
                "currently offline. FLORACARE never guesses or displays simulated diagnoses."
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
            "most_likely_problem": "Uncertain — No Forced Classification",
            "disease_category": "uncertain",
            "symptoms": [
                "Visual features did not match any single condition with enough certainty."
            ],
            "possible_causes": uncertainty_reasons
            or [
                "The plant variety or leaf condition may sit outside recognized profiles, or lighting/angle made details unclear."
            ],
            "recommended_solutions": [
                "Capture a closer, evenly lit photo of both upper and lower leaf surfaces against a plain background.",
                "Monitor whether spots expand, form rings, or show pests over the next 48 hours.",
            ],
            "preventive_measures": [
                "Keep the specimen separated from neighboring plants until symptoms clarify.",
                "Water at the soil base rather than wetting leaves.",
            ],
            "when_to_seek_expert": "Because model confidence was below safety thresholds, consult a botanist, campus horticulture lab, or local nursery if symptoms worsen.",
            "plain_summary": (
                f"The image classifier withheld a definitive diagnosis due to uncertainty ({'; '.join(uncertainty_reasons) or 'out-of-distribution or ambiguous leaf pattern'}). "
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
    if category == "healthy":
        plain_summary = (
            f"The classifier found healthy foliar patterns{f' for {plant_name}' if plant_name else ''} "
            f"(calibrated estimate: {pct}%). Continue regular moisture, light, and underside checks."
        )
    else:
        plain_summary = (
            f"Visual patterns most closely match {problem_name}"
            f"{f' on {plant_name}' if plant_name else ''} ({category.replace('_', ' ')}, calibrated estimate: {pct}%). "
            f"Verify symptoms against the checklist below before applying treatments."
        )

    return {
        "identified_plant": plant_name,
        "most_likely_problem": problem_name,
        "disease_category": category,
        "symptoms": symptoms,
        "possible_causes": causes,
        "recommended_solutions": solutions,
        "preventive_measures": prevention,
        "when_to_seek_expert": expert,
        "plain_summary": plain_summary,
    }
