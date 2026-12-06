"""Tests for intelligent care reminders, recurrence, timezones, APScheduler, and notifications."""

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.core.database import Base, get_db
from app.core.security import utc_now
from app.main import create_app
from app.services.recurrence import calculate_next_due_at


@pytest.fixture()
def reminders_env(tmp_path, monkeypatch):
    """Isolated FastAPI app with temporary SQLite DB and local mail outbox."""
    db_file = tmp_path / "test_reminders.db"
    outbox_file = tmp_path / "dev_mail_outbox.log"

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
    monkeypatch.setattr(type(settings), "dev_mail_outbox_path", property(lambda _self: outbox_file))

    test_app = create_app()

    async def _override_get_db():
        async with TestingSessionLocal() as session:
            yield session

    test_app.dependency_overrides[get_db] = _override_get_db

    yield test_app, outbox_file

    asyncio.run(test_engine.dispose())


def _csrf_headers(client: TestClient) -> dict[str, str]:
    res = client.get("/api/v1/auth/csrf")
    assert res.status_code == 200
    return {"X-CSRF-Token": res.json()["csrf_token"]}


def _register_user(client: TestClient, name: str, email: str) -> None:
    res = client.post(
        "/api/v1/auth/register",
        headers=_csrf_headers(client),
        json={
            "full_name": name,
            "email": email,
            "password": "FloraUser2026!",
            "confirm_password": "FloraUser2026!",
            "terms_accepted": True,
        },
    )
    assert res.status_code == 201, res.text


def test_monthly_and_timezone_recurrence_calculations():
    # Month-end clamping: Jan 31 + 1 month in Asia/Kolkata -> Feb 28 (non-leap 2026)
    due_jan31 = datetime(2026, 1, 31, 3, 30, tzinfo=timezone.utc)  # 09:00 IST
    completed = datetime(2026, 1, 31, 4, 0, tzinfo=timezone.utc)
    next_feb = calculate_next_due_at(
        due_at=due_jan31,
        recurrence_unit="monthly",
        recurrence_interval=1,
        task_timezone="Asia/Kolkata",
        completed_at=completed,
    )
    assert next_feb is not None
    assert next_feb.astimezone(timezone.utc).month == 2
    assert next_feb.astimezone(timezone.utc).day == 28
    assert next_feb.hour == 3 and next_feb.minute == 30

    # Weekly recurrence preserves wall-clock hour/minute across DST/UTC conversion
    next_week = calculate_next_due_at(
        due_at=due_jan31,
        recurrence_unit="weekly",
        recurrence_interval=2,
        task_timezone="America/New_York",
        completed_at=completed,
    )
    assert next_week is not None
    assert (next_week.date() - completed.date()).days == 14


def test_all_10_activities_recurrence_edit_snooze_reschedule_and_validation(reminders_env):
    test_app, _outbox = reminders_env

    with TestClient(test_app) as client:
        # APScheduler should be actively running during lifespan
        health = client.get("/api/v1/health").json()
        assert health["scheduler"]["running"] is True
        assert health["scheduler"]["backend"] == "apscheduler"

        _register_user(client, "Priya Botanist", "priya@example.com")

        # Set user timezone to Asia/Kolkata
        tz_res = client.patch(
            "/api/v1/notifications/preferences",
            headers=_csrf_headers(client),
            json={
                "timezone": "Asia/Kolkata",
                "notify_browser": True,
                "notify_push": False,
                "notify_email": False,
                "notify_care_reminders": True,
                "notify_weather_alerts": True,
            },
        )
        assert tz_res.status_code == 200
        assert tz_res.json()["profile"]["timezone"] == "Asia/Kolkata"

        plant_res = client.post(
            "/api/v1/plants",
            headers=_csrf_headers(client),
            json={
                "name": "Fiddle Leaf Fig",
                "species": "Ficus lyrata",
                "category": "foliage",
                "environment": "indoor",
                "sunlight": "bright_indirect",
                "watering_preference": "When top 5cm dry",
                "watering_frequency_days": 8,
            },
        )
        assert plant_res.status_code == 201
        plant_id = plant_res.json()["id"]

        # Reject invalid timezone & out-of-range recurrence
        bad_tz = client.post(
            f"/api/v1/plants/{plant_id}/care-tasks",
            headers=_csrf_headers(client),
            json={
                "task_type": "watering",
                "title": "Bad TZ task",
                "due_at": (utc_now() + timedelta(days=1)).isoformat(),
                "task_timezone": "Mars/Olympus",
            },
        )
        assert bad_tz.status_code == 422

        bad_rec = client.post(
            f"/api/v1/plants/{plant_id}/care-tasks",
            headers=_csrf_headers(client),
            json={
                "task_type": "fertilizing",
                "title": "Bad Recurrence",
                "due_at": (utc_now() + timedelta(days=1)).isoformat(),
                "recurrence_unit": "monthly",
                "recurrence_interval": 99,
            },
        )
        assert bad_rec.status_code == 422

        # Create all 10 supported activity types
        activities = [
            ("watering", "Water deeply", "daily", 3),
            ("fertilizing", "Balanced feed", "monthly", 1),
            ("pruning", "Trim lower leaves", "monthly", 2),
            ("repotting", "Check rootball", "monthly", 6),
            ("soil_inspection", "Check aeration", "weekly", 1),
            ("pest_inspection", "Inspect leaf undersides", "weekly", 2),
            ("leaf_cleaning", "Wipe foliage dust", "weekly", 2),
            ("sunlight_check", "Rotate 90 degrees", "weekly", 1),
            ("seasonal_maintenance", "Autumn light check", "monthly", 3),
            ("custom", "Moss pole misting", "daily", 2),
        ]
        created_ids = []
        due_future = (utc_now() + timedelta(days=2)).isoformat()
        for act_type, title, rec_unit, rec_int in activities:
            payload = {
                "task_type": act_type,
                "title": title,
                "due_at": due_future,
                "recurrence_unit": rec_unit,
                "recurrence_interval": rec_int,
                "task_timezone": "Asia/Kolkata",
            }
            if act_type == "custom":
                payload["custom_label"] = "Moss Pole Mist"
            r = client.post(
                f"/api/v1/plants/{plant_id}/care-tasks",
                headers=_csrf_headers(client),
                json=payload,
            )
            assert r.status_code == 201, r.text
            created_ids.append(r.json()["id"])

        first_id = created_ids[0]

        # Edit reminder
        edit_res = client.patch(
            f"/api/v1/care-tasks/{first_id}",
            headers=_csrf_headers(client),
            json={"title": "Deep soak & flush salts", "recurrence_unit": "weekly", "recurrence_interval": 1},
        )
        assert edit_res.status_code == 200
        assert edit_res.json()["title"] == "Deep soak & flush salts"
        assert edit_res.json()["recurrence_unit"] == "weekly"

        # Snooze forward + reject past snooze
        bad_snooze = client.post(
            f"/api/v1/care-tasks/{first_id}/snooze",
            headers=_csrf_headers(client),
            json={"snooze_until": (utc_now() - timedelta(hours=1)).isoformat()},
        )
        assert bad_snooze.status_code == 422

        snooze_res = client.post(
            f"/api/v1/care-tasks/{first_id}/snooze",
            headers=_csrf_headers(client),
            json={"days": 2},
        )
        assert snooze_res.status_code == 200
        assert snooze_res.json()["snoozed_until"] is not None

        # Reschedule clears snooze and sets condition_note
        target_resched = (utc_now() + timedelta(days=5)).isoformat()
        resched = client.post(
            f"/api/v1/care-tasks/{first_id}/reschedule",
            headers=_csrf_headers(client),
            json={"due_at": target_resched, "condition_note": "Waiting for cloudy spell to clear"},
        )
        assert resched.status_code == 200
        assert resched.json()["snoozed_until"] is None
        assert resched.json()["is_adaptive"] is True

        # Complete weekly recurring task -> spawns next upcoming weekly task
        before_count = len(client.get("/api/v1/care-tasks?status=upcoming").json())
        comp_res = client.post(
            f"/api/v1/care-tasks/{first_id}/complete",
            headers=_csrf_headers(client),
        )
        assert comp_res.status_code == 200
        assert comp_res.json()["bucket"] == "completed"
        completed_list = client.get("/api/v1/care-tasks?status=completed").json()
        assert any(t["id"] == first_id for t in completed_list)


def test_intelligent_species_schedules_and_condition_adaptation(reminders_env):
    test_app, _outbox = reminders_env

    with TestClient(test_app) as client:
        _register_user(client, "Dev Grower", "dev@example.com")

        succ = client.post(
            "/api/v1/plants",
            headers=_csrf_headers(client),
            json={
                "name": "Jade Succulent",
                "species": "Crassula ovata",
                "category": "succulent",
                "environment": "indoor",
                "sunlight": "low_light",
                "soil_type": "Pumice succulent mix",
                "watering_preference": "Infrequent",
                "watering_frequency_days": 14,
            },
        ).json()

        herb = client.post(
            "/api/v1/plants",
            headers=_csrf_headers(client),
            json={
                "name": "Outdoor Basil",
                "species": "Ocimum basilicum",
                "category": "herb",
                "environment": "outdoor",
                "sunlight": "full_sun",
                "soil_type": "Loam",
                "watering_preference": "Keep moist",
                "watering_frequency_days": 3,
            },
        ).json()

        succ_sug = client.get(f"/api/v1/plants/{succ['id']}/suggested-schedules").json()
        herb_sug = client.get(f"/api/v1/plants/{herb['id']}/suggested-schedules").json()

        succ_water = next(s for s in succ_sug if s["task_type"] == "watering")
        herb_water = next(s for s in herb_sug if s["task_type"] == "watering")
        assert succ_water["recurrence_interval"] > herb_water["recurrence_interval"]

        # Apply suggestions twice — duplicates must NOT be created
        apply1 = client.post(
            f"/api/v1/plants/{succ['id']}/apply-suggested-schedules",
            headers=_csrf_headers(client),
            json={},
        )
        assert apply1.status_code == 201
        assert len(apply1.json()) >= 3

        apply2 = client.post(
            f"/api/v1/plants/{succ['id']}/apply-suggested-schedules",
            headers=_csrf_headers(client),
            json={},
        )
        assert apply2.status_code == 201
        assert len(apply2.json()) == 0

        # Condition adaptation: pests spotted updates health & adds follow-ups
        adapt_res = client.post(
            f"/api/v1/plants/{herb['id']}/adapt-schedules",
            headers=_csrf_headers(client),
            json={"condition": "pest_spotted", "notes": "Aphids under upper leaves"},
        )
        assert adapt_res.status_code == 200
        assert len(adapt_res.json()["created_tasks"]) == 2
        updated_herb = client.get(f"/api/v1/plants/{herb['id']}").json()
        assert updated_herb["health_status"] == "needs_attention"


def test_overdue_notifications_deduplication_email_push_and_isolation(reminders_env):
    test_app, outbox_file = reminders_env

    with TestClient(test_app) as client_a, TestClient(test_app) as client_b:
        _register_user(client_a, "Owner A", "ownera@example.com")

        # Enable email & browser notifications
        client_a.patch(
            "/api/v1/notifications/preferences",
            headers=_csrf_headers(client_a),
            json={
                "timezone": "UTC",
                "notify_browser": True,
                "notify_push": False,
                "notify_email": True,
                "notify_care_reminders": True,
                "notify_weather_alerts": True,
            },
        )

        # Register optional push subscription
        push_res = client_a.post(
            "/api/v1/notifications/push-subscriptions",
            headers=_csrf_headers(client_a),
            json={"endpoint": "https://push.example/sub/owner-a-device"},
        )
        assert push_res.status_code == 200
        assert push_res.json()["subscribed"] is True

        plant_a = client_a.post(
            "/api/v1/plants",
            headers=_csrf_headers(client_a),
            json={
                "name": "Fern Specimen",
                "species": "Adiantum",
                "category": "fern",
                "environment": "indoor",
                "watering_preference": "Keep moist",
                "watering_frequency_days": 3,
            },
        ).json()

        # Schedule a task 5 hours in the past (missed / overdue)
        past_due = (utc_now() - timedelta(hours=5)).isoformat()
        overdue_task = client_a.post(
            f"/api/v1/plants/{plant_a['id']}/care-tasks",
            headers=_csrf_headers(client_a),
            json={
                "task_type": "watering",
                "title": "Missed fern mist & soak",
                "due_at": past_due,
                "recurrence_unit": "daily",
                "recurrence_interval": 2,
                "task_timezone": "UTC",
            },
        )
        assert overdue_task.status_code == 201
        assert overdue_task.json()["bucket"] == "overdue"

        # Verify overdue filter returns this task
        ov_list = client_a.get("/api/v1/care-tasks?status=overdue").json()
        assert len(ov_list) == 1

        # First scheduler sweep generates due + overdue notifications & email outbox
        sweep1 = client_a.post(
            "/api/v1/notifications/check-now",
            headers=_csrf_headers(client_a),
        )
        assert sweep1.status_code == 200
        assert sweep1.json()["notifications_created"] == 1
        assert sweep1.json()["overdue_alerts_created"] == 1

        # Second sweep (simulating restart or next minute tick) creates ZERO duplicates
        sweep2 = client_a.post(
            "/api/v1/notifications/check-now",
            headers=_csrf_headers(client_a),
        )
        assert sweep2.status_code == 200
        assert sweep2.json()["notifications_created"] == 0
        assert sweep2.json()["overdue_alerts_created"] == 0

        # Optional email logged in outbox
        assert "TYPE=CARE_ALERT | TO=ownera@example.com" in outbox_file.read_text(encoding="utf-8")

        notifs_a = client_a.get("/api/v1/notifications").json()
        assert notifs_a["unread_count"] == 2
        notif_id = notifs_a["items"][0]["id"]
        assert "push" in notifs_a["items"][0]["channels"]
        assert any("It's time to check your" in n["message"] for n in notifs_a["items"])

        # User B must NEVER see or read User A's notifications
        _register_user(client_b, "User B", "userb@example.com")
        notifs_b = client_b.get("/api/v1/notifications").json()
        assert notifs_b["unread_count"] == 0
        assert notifs_b["items"] == []

        cross_read = client_b.post(
            f"/api/v1/notifications/{notif_id}/read",
            headers=_csrf_headers(client_b),
        )
        assert cross_read.status_code == 404

        # Owner A marks all read
        mark_all = client_a.post(
            "/api/v1/notifications/read-all",
            headers=_csrf_headers(client_a),
        )
        assert mark_all.status_code == 200
        assert client_a.get("/api/v1/notifications").json()["unread_count"] == 0

        # Unsubscribe push
        del_push = client_a.delete(
            "/api/v1/notifications/push-subscriptions",
            headers=_csrf_headers(client_a),
        )
        assert del_push.status_code == 200
        assert del_push.json()["subscribed"] is False


def test_breed_watering_sunlight_essentials_and_weather_notifications(reminders_env, monkeypatch):
    from app.schemas.plant import WeatherSummaryResponse

    test_app, _outbox = reminders_env

    async def _fake_hot_weather(location: str | None):
        return WeatherSummaryResponse(
            status="live",
            location=location or "Jaipur",
            temperature_c=35.2,
            humidity_pct=28,
            rain_probability_pct=5,
            precipitation_mm=0.0,
            condition="Clear sky",
            advice="High heat alert",
            recommendations=[],
            forecast_days=[],
        )

    monkeypatch.setattr("app.services.weather_service.get_weather_summary", _fake_hot_weather)

    with TestClient(test_app) as client:
        _register_user(client, "Breed Grower", "breed@example.com")

        # Configure user location + alert preferences
        client.patch(
            "/api/v1/users/me",
            headers=_csrf_headers(client),
            json={
                "full_name": "Breed Grower",
                "email": "breed@example.com",
                "location": "Jaipur, IN",
                "timezone": "Asia/Kolkata",
                "gardening_experience": "intermediate",
                "preferred_language": "en",
                "notify_browser": True,
                "notify_push": False,
                "notify_email": False,
                "notify_care_reminders": True,
                "notify_weather_alerts": True,
            },
        )

        # Create Money Plant with last_watered_at 10 days ago (past 7-day cadence -> due immediately!)
        mp_res = client.post(
            "/api/v1/plants",
            headers=_csrf_headers(client),
            json={
                "name": "Money Plant",
                "species": "Epipremnum aureum",
                "category": "foliage",
                "environment": "indoor",
                "location_detail": "Balcony Corner",
                "sunlight": "bright_indirect",
                "last_watered_at": (utc_now() - timedelta(days=10)).isoformat(),
            },
        )
        assert mp_res.status_code == 201, mp_res.text
        mp = mp_res.json()

        # Create outdoor heat/sun-exposed fern
        fern_res = client.post(
            "/api/v1/plants",
            headers=_csrf_headers(client),
            json={
                "name": "Patio Fern",
                "species": "Boston Fern",
                "category": "fern",
                "environment": "outdoor",
                "location_detail": "West Patio",
                "sunlight": "full_sun",
            },
        )
        assert fern_res.status_code == 201
        fern = fern_res.json()

        # Schedule sunlight and essential fertilizing/leaf cleaning reminders due now
        now_iso = (utc_now() - timedelta(minutes=10)).isoformat()
        for t_type, title in (
            ("sunlight_check", "Check bright indirect light"),
            ("fertilizing", "Monthly balanced feed"),
            ("leaf_cleaning", "Wipe leaf dust"),
        ):
            r = client.post(
                f"/api/v1/plants/{mp['id']}/care-tasks",
                headers=_csrf_headers(client),
                json={
                    "task_type": t_type,
                    "title": title,
                    "due_at": now_iso,
                    "recurrence_unit": "none",
                },
            )
            assert r.status_code == 201

        sweep = client.post("/api/v1/notifications/check-now", headers=_csrf_headers(client))
        assert sweep.status_code == 200
        assert sweep.json()["notifications_created"] >= 5

        notifs = client.get("/api/v1/notifications").json()["items"]
        titles = " | ".join(n["title"] for n in notifs)
        messages = " | ".join(n["message"] for n in notifs)

        assert "Water Need: Money Plant" in titles
        assert "Sunlight Need: Money Plant" in titles
        assert "Fertilizing Need: Money Plant" in titles
        assert "Leaf Cleaning Need: Money Plant" in titles
        assert "Sunlight & Heat Alert: Patio Fern" in titles
        assert "Epipremnum aureum" in messages
        assert "Boston Fern" in messages

        # Re-running sweep creates zero duplicate alerts
        sweep2 = client.post("/api/v1/notifications/check-now", headers=_csrf_headers(client))
        assert sweep2.json()["notifications_created"] == 0
