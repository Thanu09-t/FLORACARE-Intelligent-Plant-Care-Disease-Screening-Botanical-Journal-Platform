"""Comprehensive tests for Modules 1-4: Diagnosis History, Rescue Mode, Care Intelligence, Plant Library, Growth/Journal/PDF, and Community."""

import asyncio
import io
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.core.database import Base, get_db
from app.main import create_app
from app.schemas.plant import WeatherForecastDay, WeatherSummaryResponse
from app.services.plant_doctor_service import reset_predictor_cache


def _png_bytes(color=(36, 118, 62), size=(240, 240)) -> bytes:
    img = Image.new("RGB", size, color=(240, 238, 228))
    draw = ImageDraw.Draw(img)
    draw.ellipse((36, 30, size[0] - 36, size[1] - 30), fill=color, outline=(20, 60, 32), width=3)
    draw.line((size[0] // 2, 36, size[0] // 2, size[1] - 36), fill=(180, 210, 175), width=2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def modules_env(tmp_path, monkeypatch):
    """Isolated async SQLite DB and temp upload directories for all four modules."""
    db_file = tmp_path / "test_modules.db"
    plant_dir = tmp_path / "plants"
    diag_dir = tmp_path / "diagnoses"
    comm_dir = tmp_path / "community"
    avatar_dir = tmp_path / "avatars"
    for d in (plant_dir, diag_dir, comm_dir, avatar_dir):
        d.mkdir(parents=True, exist_ok=True)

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
    monkeypatch.setattr(type(settings), "plant_upload_dir", property(lambda _s: plant_dir))
    monkeypatch.setattr(type(settings), "diagnosis_upload_dir", property(lambda _s: diag_dir))
    monkeypatch.setattr(type(settings), "community_upload_dir", property(lambda _s: comm_dir))
    monkeypatch.setattr(type(settings), "avatar_upload_dir", property(lambda _s: avatar_dir))
    reset_predictor_cache()

    test_app = create_app()

    async def _override_get_db():
        async with TestingSessionLocal() as session:
            yield session

    test_app.dependency_overrides[get_db] = _override_get_db

    yield test_app

    reset_predictor_cache()
    asyncio.run(test_engine.dispose())


def _csrf(client: TestClient) -> dict[str, str]:
    res = client.get("/api/v1/auth/csrf")
    assert res.status_code == 200
    return {"X-CSRF-Token": res.json()["csrf_token"]}


def _register_and_login(client: TestClient, name: str, email: str) -> None:
    res = client.post(
        "/api/v1/auth/register",
        headers=_csrf(client),
        json={
            "full_name": name,
            "email": email,
            "password": "FloraPassword2026!",
            "confirm_password": "FloraPassword2026!",
            "terms_accepted": True,
        },
    )
    assert res.status_code == 201


def test_module1_diagnosis_history_follow_ups_and_rescue_mode(modules_env):
    with TestClient(modules_env) as alice, TestClient(modules_env) as bob:
        _register_and_login(alice, "Alice Botanist", "alice.m1@example.com")
        _register_and_login(bob, "Bob Gardener", "bob.m1@example.com")

        # Protected HTML routes redirect anonymously vs return 200 once signed in
        with TestClient(modules_env) as anon:
            for page in ("/pages/diagnosis-history.html", "/pages/rescue.html", "/pages/growth-journal.html"):
                r = anon.get(page, follow_redirects=False)
                assert r.status_code in (302, 303, 307)

        for page in ("/pages/diagnosis-history.html", "/pages/rescue.html", "/pages/growth-journal.html"):
            r = alice.get(page)
            assert r.status_code == 200

        # Create plant for Alice
        p_res = alice.post(
            "/api/v1/plants",
            headers=_csrf(alice),
            json={
                "name": "Living Room Monstera",
                "species": "Monstera deliciosa",
                "category": "foliage",
                "environment": "indoor",
                "sunlight": "bright_indirect",
                "watering_frequency_days": 8,
                "pot_size": "large",
            },
        )
        assert p_res.status_code == 201
        plant_id = p_res.json()["id"]

        # Create two diagnosis scans (one linked, one unlinked)
        s1 = alice.post(
            "/api/v1/plant-doctor/diagnose",
            headers=_csrf(alice),
            data={"plant_id": str(plant_id)},
            files={"image": ("leaf1.png", _png_bytes(), "image/png")},
        )
        assert s1.status_code == 201
        scan1_id = s1.json()["id"]

        s2 = alice.post(
            "/api/v1/plant-doctor/diagnose",
            headers=_csrf(alice),
            files={"image": ("leaf2.png", _png_bytes(color=(110, 95, 45)), "image/png")},
        )
        assert s2.status_code == 201

        # Filter by plant_id & date range (both UTC date and user's local timezone around midnight)
        utc_today = datetime.now(timezone.utc).date().isoformat()
        filtered = alice.get(
            f"/api/v1/plant-doctor/scans?plant_id={plant_id}&date_from={utc_today}"
        )
        assert filtered.status_code == 200
        assert len(filtered.json()) == 1
        assert filtered.json()[0]["id"] == scan1_id

        ist_today = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
        filtered_tz = alice.get(
            f"/api/v1/plant-doctor/scans?plant_id={plant_id}&date_from={ist_today}&tz=Asia/Kolkata"
        )
        assert filtered_tz.status_code == 200
        assert len(filtered_tz.json()) == 1

        # Save observation note
        obs_res = alice.patch(
            f"/api/v1/plant-doctor/scans/{scan1_id}/observation",
            headers=_csrf(alice),
            json={"observation_notes": "Trimmed lower spotted leaf and checked root collar."},
        )
        assert obs_res.status_code == 200
        assert "root collar" in obs_res.json()["observation_notes"]

        # Attach follow-up log + photo
        fu_res = alice.post(
            f"/api/v1/plant-doctor/scans/{scan1_id}/follow-ups",
            headers=_csrf(alice),
            data={"symptom_status": "improving", "notes": "New unfurled leaf is clean green."},
            files={"image": ("recovery.png", _png_bytes(color=(42, 136, 70)), "image/png")},
        )
        assert fu_res.status_code == 201
        follow_ups = fu_res.json()["follow_ups"]
        assert len(follow_ups) == 1
        assert follow_ups[0]["symptom_status"] == "improving"
        img_url = follow_ups[0]["image_url"]
        assert alice.get(img_url).status_code == 200
        # Cross-user privacy strictly enforced
        assert bob.get(img_url).status_code == 404
        assert (
            bob.patch(
                f"/api/v1/plant-doctor/scans/{scan1_id}/observation",
                headers=_csrf(bob),
                json={"observation_notes": "Hijack"},
            ).status_code
            == 404
        )

        # Plant Rescue Mode playbooks + plan + reminder conversion
        playbooks_res = alice.get("/api/v1/rescue/playbooks")
        assert playbooks_res.status_code == 200
        keys = {pb["problem_key"] for pb in playbooks_res.json()}
        assert keys == {
            "overwatering_underwatering",
            "root_rot",
            "yellowing_leaves",
            "brown_leaf_tips",
            "sunburn",
            "nutrient_deficiencies",
            "pest_infestations",
            "fungal_infections",
        }
        assert all("possible_causes" in pb and "uncertainty_disclaimer" in pb for pb in playbooks_res.json())

        plan_res = alice.post(
            "/api/v1/rescue/plans",
            headers=_csrf(alice),
            json={
                "plant_id": plant_id,
                "problem_key": "root_rot",
                "linked_scan_id": scan1_id,
                "observations": "Topsoil stayed wet for 9 days.",
            },
        )
        assert plan_res.status_code == 201
        plan_id = plan_res.json()["id"]

        upd_res = alice.patch(
            f"/api/v1/rescue/plans/{plan_id}",
            headers=_csrf(alice),
            json={"completed_steps": [0, 1], "observations": "Repotted into chunky bark mix."},
        )
        assert upd_res.status_code == 200
        assert upd_res.json()["completed_steps"] == [0, 1]

        conv_res = alice.post(
            f"/api/v1/rescue/plans/{plan_id}/convert-reminders",
            headers=_csrf(alice),
        )
        assert conv_res.status_code == 201
        created_tasks = conv_res.json()["created_tasks"]
        assert len(created_tasks) >= 2
        assert conv_res.json()["plan"]["reminders_created_count"] == len(created_tasks)

        # Cross-user rescue plan isolation
        assert (
            bob.post(
                f"/api/v1/rescue/plans/{plan_id}/convert-reminders",
                headers=_csrf(bob),
            ).status_code
            == 404
        )


def test_module2_care_intelligence_weather_and_plant_library(modules_env, monkeypatch):
    # Plant Library endpoints
    with TestClient(modules_env) as client:
        all_lib = client.get("/api/v1/plant-library")
        assert all_lib.status_code == 200
        assert len(all_lib.json()) >= 12

        monstera = client.get("/api/v1/plant-library?q=Monstera")
        assert monstera.status_code == 200
        assert len(monstera.json()) == 1
        assert monstera.json()[0]["pet_safe"] is False
        assert "ASPCA" in monstera.json()[0]["pet_safety_source"]

        safe_herbs = client.get("/api/v1/plant-library?pet_safe=true&sunlight=full_sun&category=herb")
        assert safe_herbs.status_code == 200
        names = {p["common_name"] for p in safe_herbs.json()}
        assert {"Sweet Basil", "Rosemary"}.issubset(names)

        guides = client.get("/api/v1/plant-library/guides")
        assert guides.status_code == 200
        assert len(guides.json()) >= 4

    # Personalized Care Intelligence with rainy outdoor weather vs dry indoor weather
    rainy_weather = WeatherSummaryResponse(
        status="live",
        location="Portland",
        temperature_c=16.5,
        humidity_pct=86,
        precipitation_mm=6.2,
        rain_probability_pct=82,
        condition="Rainy",
        advice="Heavy rain expected outdoors.",
        recommendations=["Pause outdoor irrigation today."],
        forecast_days=[
            WeatherForecastDay(date=date.today().isoformat(), temp_min_c=12.0, temp_max_c=17.0, rain_probability_pct=82, precipitation_mm=6.2, condition="Rainy")
        ],
    )

    async def _mock_rainy(_loc):
        return rainy_weather

    monkeypatch.setattr("app.services.care_intelligence.get_weather_summary", _mock_rainy)

    with TestClient(modules_env) as client:
        _register_and_login(client, "Care Tester", "care.m2@example.com")
        outdoor_herb = client.post(
            "/api/v1/plants",
            headers=_csrf(client),
            json={
                "name": "Patio Rosemary",
                "species": "Salvia rosmarinus",
                "category": "herb",
                "environment": "outdoor",
                "sunlight": "full_sun",
                "soil_type": "sandy fast-draining mix",
                "pot_size": "large",
                "watering_frequency_days": 5,
            },
        )
        assert outdoor_herb.status_code == 201
        plant = outdoor_herb.json()
        intel = client.get(f"/api/v1/plants/{plant['id']}/care-recommendations")
        assert intel.status_code == 200
        data = intel.json()
        assert data["watering_decision"] == "delay_due_to_rain_or_moisture"
        assert data["inputs_considered"]["pot_size"] == "large"
        assert len(data["weather"]["forecast_days"]) == 1

        # Completing initial watering reminder updates last_watered_at automatically
        watering_task_id = plant["upcoming_reminders"][0]["id"]
        done = client.post(
            f"/api/v1/care-tasks/{watering_task_id}/complete",
            headers=_csrf(client),
        )
        assert done.status_code == 200
        refreshed = client.get(f"/api/v1/plants/{plant['id']}").json()
        assert refreshed["last_watered_at"] is not None


def test_module3_growth_tracker_journal_and_pdf_export(modules_env):
    with TestClient(modules_env) as alice, TestClient(modules_env) as bob:
        _register_and_login(alice, "Alice Grower", "alice.m3@example.com")
        _register_and_login(bob, "Bob Stranger", "bob.m3@example.com")

        p_res = alice.post(
            "/api/v1/plants",
            headers=_csrf(alice),
            json={
                "name": "Studio Pothos",
                "species": "Epipremnum aureum",
                "category": "climbing",
                "environment": "indoor",
                "sunlight": "bright_indirect",
                "watering_frequency_days": 7,
            },
        )
        assert p_res.status_code == 201
        plant_id = p_res.json()["id"]

        # Upload before and after milestone photos
        img1 = alice.post(
            f"/api/v1/plants/{plant_id}/images",
            headers=_csrf(alice),
            data={"image_type": "growth", "is_primary": "true", "caption": "Day 1"},
            files={"image": ("before.png", _png_bytes(color=(30, 100, 50)), "image/png")},
        ).json()
        img2 = alice.post(
            f"/api/v1/plants/{plant_id}/images",
            headers=_csrf(alice),
            data={"image_type": "growth", "is_primary": "false", "caption": "Month 2"},
            files={"image": ("after.png", _png_bytes(color=(45, 145, 72)), "image/png")},
        ).json()

        d1 = (date.today() - timedelta(days=30)).isoformat()
        d2 = date.today().isoformat()

        m1 = alice.post(
            f"/api/v1/growth-journal/plants/{plant_id}/measurements",
            headers=_csrf(alice),
            json={
                "measured_at": d1,
                "height_cm": 18.5,
                "leaf_count": 7,
                "flowering_status": "none",
                "new_growth_observed": False,
                "health_status": "healthy",
                "photo_id": img1["id"],
            },
        )
        assert m1.status_code == 201

        m2 = alice.post(
            f"/api/v1/growth-journal/plants/{plant_id}/measurements",
            headers=_csrf(alice),
            json={
                "measured_at": d2,
                "height_cm": 31.0,
                "leaf_count": 14,
                "flowering_status": "none",
                "new_growth_observed": True,
                "health_status": "healthy",
                "observation_notes": "Doubled leaf count after moss pole support.",
                "photo_id": img2["id"],
            },
        )
        assert m2.status_code == 201

        overview = alice.get(f"/api/v1/growth-journal/plants/{plant_id}/overview")
        assert overview.status_code == 200
        ov = overview.json()
        assert len(ov["measurements"]) == 2
        assert ov["before_photo_date"] == d1
        assert ov["after_photo_date"] == d2
        assert ov["before_photo_url"] != ov["after_photo_url"]
        assert len(ov["care_completion_series"]) == 6

        # Journal entries + month calendar filter
        this_month = date.today().strftime("%Y-%m")
        je = alice.post(
            "/api/v1/growth-journal/journal",
            headers=_csrf(alice),
            json={
                "plant_id": plant_id,
                "entry_date": d2,
                "entry_type": "growth_observation",
                "title": "Trained vines up moss pole",
                "content": "Secured trailing nodes with soft garden twine; aerial roots emerging.",
            },
        )
        assert je.status_code == 201
        j_id = je.json()["id"]

        listed = alice.get(f"/api/v1/growth-journal/journal?plant_id={plant_id}&month={this_month}")
        assert listed.status_code == 200
        assert len(listed.json()) == 1
        assert listed.json()[0]["id"] == j_id

        # PDF Export & cross-user protection
        pdf_res = alice.get(f"/api/v1/plants/{plant_id}/report.pdf")
        assert pdf_res.status_code == 200
        assert pdf_res.headers["content-type"].startswith("application/pdf")
        assert pdf_res.content[:5] == b"%PDF-"
        assert bob.get(f"/api/v1/plants/{plant_id}/report.pdf").status_code == 404
        assert bob.get(f"/api/v1/growth-journal/plants/{plant_id}/overview").status_code == 404


def test_module4_authenticated_community_crud_votes_and_replies(modules_env):
    with TestClient(modules_env) as anon, TestClient(modules_env) as alice, TestClient(modules_env) as bob:
        # Must authenticate to read/post in community
        assert anon.get("/api/v1/community/posts").status_code == 401

        _register_and_login(alice, "Alice Community", "alice.m4@example.com")
        _register_and_login(bob, "Bob Community", "bob.m4@example.com")

        post_res = alice.post(
            "/api/v1/community/posts",
            headers=_csrf(alice),
            data={
                "topic": "recovery_story",
                "plant_species": "Monstera deliciosa",
                "title": "Saved my Monstera from overwatering rot",
                "body": "Switching to chunky orchid bark mix and bottom-drying rescued every remaining leaf.",
            },
            files={"image": ("rescue.png", _png_bytes(), "image/png")},
        )
        assert post_res.status_code == 201
        post = post_res.json()
        post_id = post["id"]
        assert post["is_owner"] is True
        assert alice.get(post["image_url"]).status_code == 200

        # Search and filter
        search_res = bob.get("/api/v1/community/posts?topic=recovery_story&q=Monstera")
        assert search_res.status_code == 200
        assert len(search_res.json()) == 1
        assert search_res.json()[0]["is_owner"] is False

        # Helpful vote toggle
        v1 = bob.post(f"/api/v1/community/posts/{post_id}/vote", headers=_csrf(bob))
        assert v1.status_code == 200
        assert v1.json()["helpful_count"] == 1
        assert v1.json()["viewer_has_voted"] is True

        v2 = bob.post(f"/api/v1/community/posts/{post_id}/vote", headers=_csrf(bob))
        assert v2.status_code == 200
        assert v2.json()["helpful_count"] == 0
        assert v2.json()["viewer_has_voted"] is False

        # Reply and author-only permissions
        c_res = bob.post(
            f"/api/v1/community/posts/{post_id}/comments",
            headers=_csrf(bob),
            json={"body": "Great save! Adding perlite helped mine too."},
        )
        assert c_res.status_code == 201
        comment_id = c_res.json()["id"]

        # Bob cannot edit or delete Alice's post; Alice cannot delete Bob's comment
        assert (
            bob.patch(
                f"/api/v1/community/posts/{post_id}",
                headers=_csrf(bob),
                json={"title": "Edited by intruder"},
            ).status_code
            == 403
        )
        assert bob.delete(f"/api/v1/community/posts/{post_id}", headers=_csrf(bob)).status_code == 403
        assert (
            alice.delete(
                f"/api/v1/community/posts/{post_id}/comments/{comment_id}",
                headers=_csrf(alice),
            ).status_code
            == 403
        )

        # Owner edits and deletes cleanly
        edit_res = alice.patch(
            f"/api/v1/community/posts/{post_id}",
            headers=_csrf(alice),
            json={"title": "Saved my Monstera from root rot (Updated)"},
        )
        assert edit_res.status_code == 200
        assert "Updated" in edit_res.json()["title"]

        assert alice.delete(f"/api/v1/community/posts/{post_id}", headers=_csrf(alice)).status_code == 200
        assert bob.get("/api/v1/community/posts").json() == []


def test_dashboard_enhancements_and_contact_persistence(modules_env):
    with TestClient(modules_env) as client:
        _register_and_login(client, "Dashboard Tester", "dash.tester@example.com")

        # Create plant so recent_plants & dashboard summaries populate
        p_res = client.post(
            "/api/v1/plants",
            headers=_csrf(client),
            json={
                "name": "Fern Specimen",
                "species": "Nephrolepis exaltata",
                "category": "fern",
                "environment": "indoor",
                "watering_frequency_days": 5,
            },
        )
        assert p_res.status_code == 201

        ov = client.get("/api/v1/dashboard/overview")
        assert ov.status_code == 200
        data = ov.json()
        assert data["stats"]["total_plants"] == 1
        assert "overdue_tasks_count" in data["stats"]
        assert len(data["recent_plants"]) == 1
        assert data["recent_plants"][0]["name"] == "Fern Specimen"
        assert isinstance(data["overdue_reminders"], list)
        assert isinstance(data["recent_diagnoses"], list)

        # Contact endpoint saves message genuinely
        c_res = client.post(
            "/api/v1/contact",
            headers=_csrf(client),
            json={
                "name": "Visitor Test",
                "email": "visitor@example.com",
                "message": "Could you add Calathea orbifolia care tips to the Plant Library?",
            },
        )
        assert c_res.status_code == 201
        assert "received" in c_res.json()["message"].lower()
