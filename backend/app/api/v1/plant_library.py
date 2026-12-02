"""REST endpoints for Module 2 & 4: Searchable Plant Library and Knowledge Centre guides."""

from fastapi import APIRouter, Query

from app.schemas.modules import KnowledgeGuideResponse, PlantLibraryEntryResponse
from app.services.plant_library_service import (
    get_plant_library_entry,
    list_knowledge_guides,
    search_plant_library,
)

router = APIRouter(prefix="/plant-library", tags=["plant-library"])


@router.get(
    "",
    response_model=list[PlantLibraryEntryResponse],
    summary="Search botanical Plant Library with sunlight and pet-safety filters",
)
async def browse_plant_library(
    q: str | None = Query(default=None, max_length=120),
    category: str | None = Query(default=None, max_length=40),
    sunlight: str | None = Query(default=None, max_length=40),
    pet_safe: bool | None = Query(default=None),
) -> list[PlantLibraryEntryResponse]:
    """Return curated species profiles filtered by query, category, sunlight, and pet safety."""
    return search_plant_library(
        q=q,
        category=category,
        sunlight=sunlight,
        pet_safe=pet_safe,
    )


@router.get(
    "/guides",
    response_model=list[KnowledgeGuideResponse],
    summary="List curated Knowledge Centre botanical guides",
)
async def browse_knowledge_guides(
    q: str | None = Query(default=None, max_length=120),
) -> list[KnowledgeGuideResponse]:
    """Return evidence-grounded horticulture guides for watering science, photography, and pet safety."""
    return list_knowledge_guides(q=q)


@router.get(
    "/{slug}",
    response_model=PlantLibraryEntryResponse,
    summary="Fetch full details for a Plant Library species",
)
async def read_plant_library_entry(slug: str) -> PlantLibraryEntryResponse:
    """Return complete care profile, common diseases, propagation, and ASPCA pet safety info."""
    return get_plant_library_entry(slug)
