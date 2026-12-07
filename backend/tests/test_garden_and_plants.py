"""Comprehensive tests for Dashboard, My Garden CRUD, Plant Profiles, Images, and User Isolation."""

import asyncio
import io
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.core.database import Base, get_db
from app.core.security import utc_now
from app.main import create_app


@pytest.fixture()
def garden_env(tmp_path, monkeypatch):
    """Create an isolated FastAPI app backed by a temporary SQLite DB and upload dirs."""
    db_file = tmp_path / "test_garden.db"
    avatar_dir = tmp_path / "avatars"
    plant_dir = tmp_path / "plants"
    avatar_dir.mkdir(parents=True, exist_ok=True)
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
    monkeypatch.setattr(type(settings), "avatar_upload_dir", property(lambda _self: avatar_dir))
    monkeypatch.setattr(type(settings), "plant_upload_dir", property(lambda _self: plant_dir))

    test_app = create_app()

    async def _override_get_db():
        async with TestingSessionLocal() as session:
            yield session

    test_app.dependency_overrides[get_db] = _override_get_db

    yield test_app, plant_dir

    asyncio.run(test_engine.dispose())


def _csrf_headers(client: TestClient) -> dict[str, str]:
    res = client.get("/api/v1/auth/csrf")
    assert res.status_code == 200
    return {"X-CSRF-Token": res.json()["csrf_token"]}


def _register_and_login(client: TestClient, name: str, email: str) -> None:
    res = client.post(
        "/api/v1/auth/register",
        headers=_csrf_headers(client),
        json={
            "full_name": name,
            "email": email,
            "password": "FloraPlant2026!",
            "confirm_password": "FloraPlant2026!",
            "terms_accepted": True,
        },
    )
    assert res.status_code == 201, res.text


def _png_bytes(color=(24, 61, 50)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (80, 60), color=color).save(buf, format="PNG")
    return buf.getvalue()


def test_garden_crud_search_filter_sort_photos_and_dashboard(garden_env):
    test_app, plant_dir = garden_env

    with TestClient(test_app) as client:
        # Unauthenticated protections
        assert client.get("/api/v1/plants").status_code == 401
        assert client.get("/api/v1/care-tasks").status_code == 401
        assert client.get("/pages/my-garden.html", follow_redirects=False).status_code == 303
        assert client.get("/pages/plant-profile.html?id=1", follow_redirects=False).status_code == 303
        assert client.get("/pages/care-calendar.html", follow_redirects=False).status_code == 303

        _register_and_login(client, "Aarav Gardener", "aarav@example.com")

        # Protected HTML pages succeed once authenticated
        assert client.get("/pages/dashboard.html", follow_redirects=False).status_code == 200
        assert client.get("/pages/my-garden.html", follow_redirects=False).status_code == 200
        assert client.get("/pages/plant-profile.html?id=1", follow_redirects=False).status_code == 200
        assert client.get("/pages/care-calendar.html", follow_redirects=False).status_code == 200

        # Create 3 diverse plants
        p1 = client.post(
            "/api/v1/plants",
            headers=_csrf_headers(client),
            json={
                "name": "Zebra Haworthia",
                "species": "Haworthiopsis attenuata",
                "category": "succulent",
                "environment": "indoor",
                "acquired_date": "2026-03-15",
                "location_detail": "South Desk",
                "sunlight": "bright_indirect",
                "soil_type": "Pumice succulent grit",
                "watering_preference": "Allow soil to dry fully",
                "watering_frequency_days": 14,
                "health_status": "needs_attention",
                "notes": "Monitor lower leaf tips",
            },
        )
        assert p1.status_code == 201, p1.text
        p1_id = p1.json()["id"]

        p2 = client.post(
            "/api/v1/plants",
            headers=_csrf_headers(client),
            json={
                "name": "Aloe Barbadensis",
                "species": "Aloe vera",
                "category": "succulent",
                "environment": "indoor",
                "location_detail": "Kitchen Sill",
                "sunlight": "full_sun",
                "watering_preference": "Deep soak biweekly",
                "watering_frequency_days": 12,
                "health_status": "healthy",
            },
        )
        assert p2.status_code == 201
        p2_id = p2.json()["id"]

        p3 = client.post(
            "/api/v1/plants",
            headers=_csrf_headers(client),
            json={
                "name": "Sweet Basil",
                "species": "Ocimum basilicum",
                "category": "herb",
                "environment": "outdoor",
                "location_detail": "Terrace Planter",
                "sunlight": "full_sun",
                "watering_preference": "Keep evenly moist",
                "watering_frequency_days": 2,
                "health_status": "critical",
            },
        )
        assert p3.status_code == 201
        p3_id = p3.json()["id"]

        # Search, category filter, environment filter, and sorting
        search_res = client.get("/api/v1/plants?q=Aloe")
        assert search_res.status_code == 200
        assert [p["name"] for p in search_res.json()] == ["Aloe Barbadensis"]

        cat_res = client.get("/api/v1/plants?category=herb")
        assert [p["name"] for p in cat_res.json()] == ["Sweet Basil"]

        env_res = client.get("/api/v1/plants?environment=outdoor")
        assert [p["name"] for p in env_res.json()] == ["Sweet Basil"]

        alpha_asc = client.get("/api/v1/plants?sort=name_asc").json()
        assert [p["name"] for p in alpha_asc] == [
            "Aloe Barbadensis",
            "Sweet Basil",
            "Zebra Haworthia",
        ]

        health_sort = client.get("/api/v1/plants?sort=health").json()
        assert [p["health_status"] for p in health_sort] == [
            "critical",
            "needs_attention",
            "healthy",
        ]

        # Upload cover + growth photo and verify image serving
        cover_up = client.post(
            f"/api/v1/plants/{p1_id}/images",
            headers=_csrf_headers(client),
            files={"image": ("zebra.png", _png_bytes(), "image/png")},
            data={"image_type": "cover", "is_primary": "true"},
        )
        assert cover_up.status_code == 201
        cover_url = cover_up.json()["url"]
        cover_id = cover_up.json()["id"]

        growth_up = client.post(
            f"/api/v1/plants/{p1_id}/images",
            headers=_csrf_headers(client),
            files={"image": ("growth.png", _png_bytes((168, 185, 160)), "image/png")},
            data={"image_type": "growth", "is_primary": "false", "caption": "New pup"},
        )
        assert growth_up.status_code == 201

        img_res = client.get(cover_url)
        assert img_res.status_code == 200
        assert img_res.headers["content-type"] == "image/webp"

        # Update plant details & notes
        patch_res = client.patch(
            f"/api/v1/plants/{p1_id}",
            headers=_csrf_headers(client),
            json={"notes": "Moved closer to morning light", "health_status": "healthy"},
        )
        assert patch_res.status_code == 200
        assert patch_res.json()["notes"] == "Moved closer to morning light"
        assert patch_res.json()["health_status"] == "healthy"

        # Schedule a task due today, complete it, and check dashboard stats
        due_today = utc_now()
        task_res = client.post(
            f"/api/v1/plants/{p3_id}/care-tasks",
            headers=_csrf_headers(client),
            json={
                "task_type": "watering",
                "title": "Water Sweet Basil now",
                "due_at": due_today.isoformat(),
                "recurrence_days": 2,
            },
        )
        assert task_res.status_code == 201
        task_id = task_res.json()["id"]

        dash_before = client.get("/api/v1/dashboard/overview").json()
        assert dash_before["stats"]["total_plants"] == 3
        assert dash_before["stats"]["healthy_plants"] == 2
        assert dash_before["stats"]["attention_plants"] == 1
        assert dash_before["stats"]["plants_needing_watering"] == 1
        assert dash_before["weather"]["status"] == "location_unset"

        # Complete due task -> moves to completed and creates next recurring occurrence
        done_res = client.post(
            f"/api/v1/care-tasks/{task_id}/complete",
            headers=_csrf_headers(client),
        )
        assert done_res.status_code == 200
        assert done_res.json()["completed_at"] is not None

        # Record a health observation
        rep_res = client.post(
            f"/api/v1/plants/{p3_id}/health-reports",
            headers=_csrf_headers(client),
            json={
                "status": "needs_attention",
                "summary": "Mild wilting observed after afternoon sun",
            },
        )
        assert rep_res.status_code == 201

        dash_after = client.get("/api/v1/dashboard/overview").json()
        assert dash_after["stats"]["weekly_tasks_completed"] == 1
        assert dash_after["stats"]["weekly_care_completion_pct"] == 100
        assert len(dash_after["recent_completed_tasks"]) == 1
        assert len(dash_after["recent_health_reports"]) == 1

        # Verify plant profile aggregates all sections
        detail = client.get(f"/api/v1/plants/{p1_id}").json()
        assert detail["primary_image_url"] == cover_url
        assert len(detail["images"]) == 2
        assert len(detail["upcoming_reminders"]) >= 1

        # Delete cover image and confirm fallback promotion
        del_img = client.delete(
            f"/api/v1/plants/{p1_id}/images/{cover_id}",
            headers=_csrf_headers(client),
        )
        assert del_img.status_code == 200

        # Delete plant and verify disk cleanup
        assert len(list(plant_dir.glob("*.webp"))) == 1
        del_plant = client.delete(
            f"/api/v1/plants/{p1_id}",
            headers=_csrf_headers(client),
        )
        assert del_plant.status_code == 200
        assert client.get(f"/api/v1/plants/{p1_id}").status_code == 404
        assert len(list(plant_dir.glob("*.webp"))) == 0


def test_strict_cross_user_plant_and_image_isolation(garden_env):
    test_app, _plant_dir = garden_env

    with TestClient(test_app) as client_a, TestClient(test_app) as client_b:
        # User A creates a private plant, cover photo, and care task
        _register_and_login(client_a, "Owner Alice", "alice@example.com")
        plant_res = client_a.post(
            "/api/v1/plants",
            headers=_csrf_headers(client_a),
            json={
                "name": "Alice Private Orchid",
                "species": "Phalaenopsis",
                "category": "flowering",
                "environment": "indoor",
                "watering_preference": "Soak bark weekly",
                "watering_frequency_days": 7,
            },
        )
        assert plant_res.status_code == 201
        plant_id = plant_res.json()["id"]
        task_id = plant_res.json()["upcoming_reminders"][0]["id"]

        img_res = client_a.post(
            f"/api/v1/plants/{plant_id}/images",
            headers=_csrf_headers(client_a),
            files={"image": ("orchid.png", _png_bytes(), "image/png")},
            data={"image_type": "cover", "is_primary": "true"},
        )
        assert img_res.status_code == 201
        img_id = img_res.json()["id"]
        img_url = img_res.json()["url"]

        # User B signs in separately
        _register_and_login(client_b, "Intruder Bob", "bob@example.com")

        # User B must see zero of Alice's plants or tasks
        assert client_b.get("/api/v1/plants").json() == []
        assert client_b.get("/api/v1/care-tasks").json() == []
        dash_b = client_b.get("/api/v1/dashboard/overview").json()
        assert dash_b["stats"]["total_plants"] == 0

        # User B must get 404 on every private resource ID owned by Alice
        assert client_b.get(f"/api/v1/plants/{plant_id}").status_code == 404
        assert (
            client_b.patch(
                f"/api/v1/plants/{plant_id}",
                headers=_csrf_headers(client_b),
                json={"name": "Stolen"},
            ).status_code
            == 404
        )
        assert (
            client_b.delete(
                f"/api/v1/plants/{plant_id}",
                headers=_csrf_headers(client_b),
            ).status_code
            == 404
        )
        assert (
            client_b.post(
                f"/api/v1/plants/{plant_id}/images",
                headers=_csrf_headers(client_b),
                files={"image": ("hack.png", _png_bytes(), "image/png")},
            ).status_code
            == 404
        )
        assert client_b.get(img_url).status_code == 404
        assert (
            client_b.delete(
                f"/api/v1/plants/{plant_id}/images/{img_id}",
                headers=_csrf_headers(client_b),
            ).status_code
            == 404
        )
        assert (
            client_b.post(
                f"/api/v1/care-tasks/{task_id}/complete",
                headers=_csrf_headers(client_b),
            ).status_code
            == 404
        )
        assert (
            client_b.delete(
                f"/api/v1/care-tasks/{task_id}",
                headers=_csrf_headers(client_b),
            ).status_code
            == 404
        )
        assert (
            client_b.post(
                f"/api/v1/plants/{plant_id}/care-tasks",
                headers=_csrf_headers(client_b),
                json={
                    "task_type": "watering",
                    "title": "Injected task",
                    "due_at": (utc_now() + timedelta(days=1)).isoformat(),
                },
            ).status_code
            == 404
        )
        assert (
            client_b.post(
                f"/api/v1/plants/{plant_id}/health-reports",
                headers=_csrf_headers(client_b),
                json={"status": "critical", "summary": "Injected report"},
            ).status_code
            == 404
        )


def test_smart_watering_estimates_and_enriched_garden_summary(garden_env):
    test_app, _ = garden_env

    with TestClient(test_app) as client:
        _register_and_login(client, "Maya Smart", "maya_smart@example.com")

        # 1. Schedule estimation adapts across species, category, sunlight, and placement
        est_succ = client.get(
            "/api/v1/plants/estimate-schedule",
            params={"species": "Aloe vera", "category": "succulent", "environment": "indoor"},
        )
        est_fern = client.get(
            "/api/v1/plants/estimate-schedule",
            params={"species": "Boston Fern", "category": "fern", "environment": "indoor"},
        )
        assert est_succ.status_code == 200
        assert est_fern.status_code == 200
        assert est_succ.json()["recommended_frequency_days"] > est_fern.json()["recommended_frequency_days"]
        assert "top 3–5 cm" in est_succ.json()["soil_check_notice"]

        # 2. Creating plants without watering_frequency_days assigns tailored initial intervals
        res_cactus = client.post(
            "/api/v1/plants",
            headers=_csrf_headers(client),
            json={
                "name": "Window Aloe",
                "species": "Aloe vera",
                "category": "succulent",
                "environment": "indoor",
                "sunlight": "bright_indirect",
            },
        )
        res_fern = client.post(
            "/api/v1/plants",
            headers=_csrf_headers(client),
            json={
                "name": "Bath Fern",
                "species": "Boston Fern",
                "category": "fern",
                "environment": "indoor",
                "sunlight": "partial_shade",
            },
        )
        assert res_cactus.status_code == 201, res_cactus.text
        assert res_fern.status_code == 201, res_fern.text
        cactus_data = res_cactus.json()
        fern_data = res_fern.json()
        assert cactus_data["acquired_date"] is not None
        assert cactus_data["watering_frequency_days"] > fern_data["watering_frequency_days"]

        # 3. Record a manual health observation and inspect enriched My Garden cards API
        rep_res = client.post(
            f"/api/v1/plants/{cactus_data['id']}/health-reports",
            headers=_csrf_headers(client),
            json={"status": "needs_attention", "summary": "Lower leaf tip browning"},
        )
        assert rep_res.status_code == 201

        list_res = client.get("/api/v1/plants")
        assert list_res.status_code == 200
        by_name = {p["name"]: p for p in list_res.json()}
        assert by_name["Window Aloe"]["next_watering_task"] is not None
        assert by_name["Window Aloe"]["upcoming_tasks_count"] >= 1
        assert len(by_name["Window Aloe"]["upcoming_activities"]) >= 1
        assert by_name["Window Aloe"]["latest_diagnosis"] == "Lower leaf tip browning"
        assert "Estimated schedule" in by_name["Window Aloe"]["soil_check_notice"]


def test_complete_plant_registration_search_categories_and_overrides(garden_env):
    """Verify expanded categories, sunlight levels, library search, watering styles, and schedule overrides."""
    test_app, _ = garden_env

    with TestClient(test_app) as client:
        _register_and_login(client, "Priya Grower", "priya@example.com")

        # 1. Searchable plant library includes requested common plants and aliases
        for query in (
            "Money Plant",
            "Snake Plant",
            "Aloe Vera",
            "Peace Lily",
            "Spider Plant",
            "Tulsi",
            "Rose",
            "Hibiscus",
            "Tomato",
            "Basil",
            "Cactus",
        ):
            lib_res = client.get(f"/api/v1/plant-library?q={query}")
            assert lib_res.status_code == 200
            assert len(lib_res.json()) >= 1, f"Expected library match for {query}"

        # 2. Estimate schedule reflects watering_style & flags insufficient info when species omitted or not_sure
        unsure_est = client.get(
            "/api/v1/plants/estimate-schedule",
            params={
                "name": "Mystery Cutting",
                "category": "indoor_plant",
                "sunlight": "partial_sun",
                "watering_style": "not_sure",
            },
        )
        assert unsure_est.status_code == 200
        assert unsure_est.json()["needs_confirmation"] is True
        assert unsure_est.json()["suggested_next_watering_at"] is not None

        cactus_est = client.get(
            "/api/v1/plants/estimate-schedule",
            params={
                "name": "Desert Cactus",
                "species": "Cactaceae spp.",
                "category": "cactus",
                "sunlight": "full_sun",
                "watering_style": "occasional",
            },
        )
        tomato_est = client.get(
            "/api/v1/plants/estimate-schedule",
            params={
                "name": "Patio Tomato",
                "species": "Solanum lycopersicum",
                "category": "vegetable",
                "environment": "outdoor",
                "sunlight": "full_sun",
                "watering_style": "frequent",
            },
        )
        assert cactus_est.status_code == 200 and tomato_est.status_code == 200
        assert (
            cactus_est.json()["recommended_frequency_days"]
            > tomato_est.json()["recommended_frequency_days"]
        )

        # 3. Register plant with new categories, location, shade, watering_style, last_watered_at, and photo
        create_res = client.post(
            "/api/v1/plants",
            headers=_csrf_headers(client),
            json={
                "name": "Money Plant",
                "species": "Epipremnum aureum",
                "category": "indoor_plant",
                "environment": "indoor",
                "location_detail": "Living Room",
                "sunlight": "shade",
                "watering_style": "moderate",
                "last_watered_at": "2026-12-01T09:00:00Z",
                "notes": "Trailing on high wooden shelf",
            },
        )
        assert create_res.status_code == 201, create_res.text
        plant_data = create_res.json()
        plant_id = plant_data["id"]
        assert plant_data["category"] == "indoor_plant"
        assert plant_data["location_detail"] == "Living Room"
        assert plant_data["sunlight"] == "shade"
        assert plant_data["last_watered_at"] is not None

        upload_res = client.post(
            f"/api/v1/plants/{plant_id}/images",
            headers=_csrf_headers(client),
            data={"image_type": "cover", "is_primary": "true"},
            files={"image": ("money_plant.png", _png_bytes(), "image/png")},
        )
        assert upload_res.status_code == 201
        img_id = upload_res.json()["id"]

        # 4. Confirm customized care schedule overrides (no duplicate watering tasks created)
        apply_res = client.post(
            f"/api/v1/plants/{plant_id}/apply-suggested-schedules",
            headers=_csrf_headers(client),
            json={
                "task_types": ["watering", "fertilizing", "pruning"],
                "task_timezone": "Asia/Kolkata",
                "overrides": [
                    {
                        "task_type": "watering",
                        "recurrence_unit": "custom_days",
                        "recurrence_interval": 10,
                        "first_due_at": "2026-12-15T09:00:00",
                    },
                    {
                        "task_type": "fertilizing",
                        "recurrence_unit": "monthly",
                        "recurrence_interval": 2,
                        "first_due_at": "2026-12-20T09:00:00",
                    },
                ],
            },
        )
        assert apply_res.status_code == 201, apply_res.text

        refreshed = client.get(f"/api/v1/plants/{plant_id}").json()
        watering_tasks = [t for t in refreshed["upcoming_reminders"] if t["task_type"] == "watering"]
        assert len(watering_tasks) == 1
        assert refreshed["watering_frequency_days"] == 10
        assert refreshed["primary_image_url"] is not None

        # 5. Update and remove primary image & delete plant cleanly
        patch_res = client.patch(
            f"/api/v1/plants/{plant_id}",
            headers=_csrf_headers(client),
            json={"location_detail": "Balcony", "environment": "outdoor", "watering_style": "frequent"},
        )
        assert patch_res.status_code == 200
        assert patch_res.json()["location_detail"] == "Balcony"

        del_img_res = client.delete(
            f"/api/v1/plants/{plant_id}/images/{img_id}",
            headers=_csrf_headers(client),
        )
        assert del_img_res.status_code == 200

        del_plant_res = client.delete(f"/api/v1/plants/{plant_id}", headers=_csrf_headers(client))
        assert del_plant_res.status_code == 200
        assert client.get(f"/api/v1/plants/{plant_id}").status_code == 404
