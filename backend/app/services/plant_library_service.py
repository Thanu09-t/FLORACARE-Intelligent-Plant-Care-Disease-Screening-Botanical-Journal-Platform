"""Searchable Plant Library and Knowledge Centre guides."""

import json
from pathlib import Path

from fastapi import HTTPException, status

from app.schemas.modules import KnowledgeGuideResponse, PlantLibraryEntryResponse

_LIBRARY_PATH = Path(__file__).resolve().parents[1] / "data" / "plant_library.json"

_KNOWLEDGE_GUIDES: list[KnowledgeGuideResponse] = [
    KnowledgeGuideResponse(
        slug="watering-beyond-fixed-calendars",
        category="Watering Science",
        title="Why Plants Should Never Be Watered on Fixed Day Counts Alone",
        summary="Soil dry-down speed changes drastically with pot size, sunlight, humidity, rainfall, and seasonal growth.",
        key_points=[
            "Small terracotta pots dry several times faster than glazed large containers.",
            "Cool rainy weeks drop transpiration—watering outdoors right before rain wastes water and suffocates roots.",
            "Always combine species baseline with a finger-depth soil touch test and live local weather.",
        ],
        source_note="Horticultural container-watering fundamentals",
    ),
    KnowledgeGuideResponse(
        slug="distinguishing-overwatering-vs-thirst",
        category="Diagnostics & Rescue",
        title="Overwatering vs. Underwatering: Telling Wilting Symptoms Apart",
        summary="Both waterlogged dying roots and parched soil can make leaves droop; soil moisture and root firmness tell them apart.",
        key_points=[
            "Overwatered leaves often feel limp, yellow, or translucent while topsoil remains dark and damp.",
            "Underwatered leaves turn papery or curled with dry soil pulling away from pot edges.",
            "When root rot is suspected, inspect roots directly before watering again.",
        ],
        source_note="Botanical root-zone diagnostic guide",
    ),
    KnowledgeGuideResponse(
        slug="plantvillage-vs-real-world-photos",
        category="AI & Photography",
        title="Capturing Smartphone Leaf Photos for Reliable AI Screening",
        summary="Lab-controlled datasets like PlantVillage have plain backgrounds; clear natural daylight helps real-world inference.",
        key_points=[
            "Photograph a single symptomatic leaf in bright indirect daylight without harsh flash glare.",
            "Keep the lesion in sharp focus—motion blur causes quality gates to request a retake.",
            "Treat low-confidence or out-of-distribution flags as a prompt to inspect further rather than guessing.",
        ],
        source_note="FLORACARE Computer Vision Validation Guidelines",
    ),
    KnowledgeGuideResponse(
        slug="pet-safety-houseplant-checklist",
        category="Home & Pet Safety",
        title="Understanding Pet-Safe vs. Toxic Houseplants",
        summary="Common aroids (Monstera, Pothos, Peace Lily) contain calcium oxalates, while ferns, Calatheas, and Moth Orchids are ASPCA non-toxic.",
        key_points=[
            "Even non-toxic plants can cause mild stomach upset if pets chew large amounts of foliage.",
            "Keep toxic plants on elevated shelves or choose ASPCA-verified non-toxic species in reach of curious cats and dogs.",
            "Always confirm exact botanical species names—Haworthia is safe while Aloe vera is toxic.",
        ],
        source_note="ASPCA Toxic and Non-Toxic Plants Database reference",
    ),
]


def _load_library() -> list[PlantLibraryEntryResponse]:
    if not _LIBRARY_PATH.exists():
        return []
    raw = json.loads(_LIBRARY_PATH.read_text(encoding="utf-8"))
    return [PlantLibraryEntryResponse(**item) for item in raw]


def search_plant_library(
    *,
    q: str | None = None,
    category: str | None = None,
    sunlight: str | None = None,
    pet_safe: bool | None = None,
) -> list[PlantLibraryEntryResponse]:
    items = _load_library()

    if q and q.strip():
        needle = q.strip().lower()
        items = [
            item
            for item in items
            if needle in item.common_name.lower()
            or needle in item.scientific_name.lower()
            or needle in item.description.lower()
            or any(needle in alias.lower() for alias in item.aliases)
            or any(needle in d.lower() for d in item.common_diseases)
        ]

    if category and category != "all":
        items = [item for item in items if item.category == category]

    if sunlight and sunlight != "all":
        items = [item for item in items if item.sunlight_code == sunlight]

    if pet_safe is not None:
        items = [item for item in items if item.pet_safe is pet_safe]

    return items


def get_plant_library_entry(slug: str) -> PlantLibraryEntryResponse:
    for item in _load_library():
        if item.slug == slug:
            return item
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND, detail="Plant library profile not found."
    )


def list_knowledge_guides(*, q: str | None = None) -> list[KnowledgeGuideResponse]:
    guides = _KNOWLEDGE_GUIDES
    if q and q.strip():
        needle = q.strip().lower()
        guides = [
            g
            for g in guides
            if needle in g.title.lower()
            or needle in g.summary.lower()
            or needle in g.category.lower()
        ]
    return guides
