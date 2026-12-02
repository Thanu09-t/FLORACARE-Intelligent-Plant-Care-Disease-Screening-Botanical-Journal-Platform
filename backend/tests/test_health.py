"""Automated tests for FLORACARE foundation endpoints."""

from fastapi.testclient import TestClient

from app.main import app


def test_health_endpoint_reports_real_database_status():
    with TestClient(app) as client:
        response = client.get("/api/v1/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["service"] == "FLORACARE"
    assert payload["status"] == "ok"
    assert payload["database"]["connected"] is True
    assert payload["database"]["dialect"] == "sqlite"
    assert "scheduler" in payload


def test_frontend_index_and_routes_are_served():
    expected_routes = [
        "/",
        "/pages/garden.html",
        "/pages/plant-doctor.html",
        "/pages/plant-library.html",
        "/pages/community.html",
        "/pages/login.html",
        "/pages/register.html",
        "/pages/forgot-password.html",
        "/pages/reset-password.html",
        "/pages/contact.html",
        "/pages/privacy.html",
        "/pages/terms.html",
        "/pages/system-status.html",
        "/assets/images/hero-garden.jpg",
        "/assets/images/care-studio.jpg",
        "/assets/images/plant-doctor-leaf.jpg",
        "/assets/images/community-greenhouse.jpg",
        "/css/landing.css",
        "/css/auth.css",
        "/css/garden.css",
        "/css/calendar.css",
        "/css/doctor.css",
        "/css/modules.css",
        "/js/landing.js",
        "/js/auth.js",
        "/js/profile.js",
        "/js/garden.js",
        "/js/plant-profile.js",
        "/js/care-calendar.js",
        "/js/plant-doctor.js",
        "/js/diagnosis-history.js",
        "/js/rescue.js",
        "/js/plant-library.js",
        "/js/growth-journal.js",
        "/js/community.js",
        "/js/plant-formatters.js",
        "/js/notification-center.js",
        "/sw.js",
    ]
    with TestClient(app) as client:
        for route in expected_routes:
            response = client.get(route)
            assert response.status_code == 200, f"Route failed: {route}"

        index_html = client.get("/").text
        assert "Grow Better." in index_html
        assert "Live Greener." in index_html
