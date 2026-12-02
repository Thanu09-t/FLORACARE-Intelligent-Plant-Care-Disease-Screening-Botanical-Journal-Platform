# FLORACARE — Architectural & File Guide

## 1. Design Philosophy

FLORACARE separates **presentation (`frontend/`)**, **API & persistence (`backend/`)**, and **computer vision (`ai/`)** so each subsystem can be developed, tested, and deployed independently.

---

## 2. Folder & File Breakdown

### Root Files
- `.env.example`: Template listing all environment variables (`DATABASE_URL`, `CORS_ORIGINS`, weather provider settings, AI checkpoint paths, APScheduler timezone).
- `.gitignore`: Prevents committing `.env`, local SQLite `.db` files, Python caches, datasets, and large model weights.
- `requirements.txt`: Python dependencies across FastAPI, SQLAlchemy (async SQLite & PostgreSQL drivers), Alembic, APScheduler, and PyTorch.

### `frontend/` — HTML5, CSS3 & Vanilla ES6+ Modules
- `frontend/index.html`: Complete 11-section editorial landing page (Navigation, Hero, Platform Intro, 6 Core Features, Interactive AI Plant Doctor upload preview, Interactive Sample Care Calendar, How It Works, Community Greenhouse, Clearly-marked Sample Testimonials, Evergreen Final CTA, and 4-column Footer).
- `frontend/pages/`: Dedicated multi-page routes (`register.html`, `login.html`, `forgot-password.html`, `reset-password.html`, `dashboard.html`, `profile.html`, `my-garden.html`, `plant-profile.html`, `care-calendar.html`, `garden.html`, `plant-doctor.html`, `plant-library.html`, `community.html`, `contact.html`, `privacy.html`, `terms.html`, and `system-status.html`).
- `frontend/css/tokens.css`: Global CSS custom properties—exact color palette (`#183D32`, `#102D25`, `#A8B9A0`, `#DCE6D8`, `#F7F5ED`, `#FFFDF7`, `#C47F62`, `#28332D`), semantic status tokens, font stacks, spacing grid, radii, subtle evergreen shadows, and motion curves.
- `frontend/css/reset.css`: Accessible box-sizing, reduced-motion media query handling, keyboard focus rings, and `.sr-only` / `.skip-link` helpers.
- `frontend/css/typography.css`: Editorial serif heading styles (`Playfair Display` / `DM Serif Display`) paired with `Inter` body text and refined line-heights.
- `frontend/css/layout.css`: Responsive container system, asymmetric editorial split grids, and multi-column grids (`640px`, `768px`, `1024px`).
- `frontend/css/navigation.css`: Sticky translucent header, brand wordmark lockup, mobile hamburger drawer, and 4-column footer styling.
- `frontend/css/components.css`: Reusable UI primitives—button variants + `.is-loading` spinner state, card surfaces, status badges, accessible form controls with error/success feedback, callouts, loading skeletons, and toast alerts.
- `frontend/css/landing.css`: Landing-page section styles, progressive `[data-reveal]` scroll animations, interactive upload dropzone, care calendar toolbar/tabs, step cards, evergreen CTA banner, and sub-page headers.
- `frontend/css/auth.css`: Authentication split layout, password show/hide controls, strength rule chips, profile avatar uploader, and dashboard metric cards.
- `frontend/css/garden.css`: Dashboard KPI & weather cards, My Garden filter toolbar & specimen grid, Plant Profile detail layout & growth gallery, and accessible modal dialogs.
- `frontend/css/calendar.css`: Care Calendar bucket strip, Daily/Weekly/Monthly views, notification bell dropdown, and smart schedule cards.
- `frontend/css/doctor.css`: AI Plant Doctor dropzone, WebRTC camera viewfinder, scan loading overlay, quality metrics, and diagnosis report layout.
- `frontend/css/modules.css`: Diagnosis History comparison cards, Plant Rescue Mode playbooks, Weather 3-day forecast & care intelligence panels, Plant Library grid, SVG Growth Charts, Before/After slider, Calendar Journal, and Community discussions.
- `frontend/css/main.css`: Single stylesheet entrypoint importing CSS layers in deterministic cascade order plus shared showcase helpers.
- `frontend/sw.js`: Service Worker handling optional Web Push notifications and notification click navigation.
- `frontend/js/config.js`: Resolves `apiBaseUrl` cleanly across FastAPI same-origin serving and separate local static servers.
- `frontend/js/api.js`: Reusable Fetch API wrapper with `credentials: "include"`, automatic double-submit `X-CSRF-Token` header attachment, `AbortController` timeouts, `ApiError` handling, and REST helpers across all modules.
- `frontend/js/ui.js`: Reusable `setButtonLoading()`, `showToast()`, and `copyToClipboard()` helpers.
- `frontend/js/navigation.js`: Sticky header scroll listener, mobile drawer toggle with `Escape` key handling, and `IntersectionObserver` active section links.
- `frontend/js/notifications.js`: Browser Notifications API capability inspection, permission request flow, and safe notification dispatch.
- `frontend/js/forms.js`: Reusable client-side validation helpers (`setFieldState`, `validateText`, `validateNumberRange`).
- `frontend/js/landing.js`: Progressive scroll reveal, local leaf image upload preview & validation (without fake diagnoses), and interactive sample care calendar + notification toggle.
- `frontend/js/auth.js`: Registration, login, show/hide password toggles, forgot/reset password flows, and dynamic authenticated navbar rendering without browser storage tokens.
- `frontend/js/profile.js`: Protected dashboard overview hydration (real plant KPIs, care tasks, reports, 3-day weather forecast) and profile/avatar/notification settings management.
- `frontend/js/plant-formatters.js`: Shared botanical labels, date formatters, and health badge helpers.
- `frontend/js/garden.js`: My Garden search, filters, sorting, add/edit modal, photo upload, and delete confirmation controller.
- `frontend/js/plant-profile.js`: Individual plant profile controller (cover/growth photos, Personalized Care Intelligence, care reminders, activity log, health reports, PDF report export, and personal notes).
- `frontend/js/care-calendar.js`: Professional Daily/Weekly/Monthly care calendar, 10-activity reminder modal, snooze/reschedule, smart schedule suggestions, and condition adaptation.
- `frontend/js/notification-center.js`: In-website notification bell, unread counter, periodic polling, and deduplicated browser notification dispatch.
- `frontend/js/plant-doctor.js`: Dedicated AI Plant Doctor upload, drag-drop, device camera capture, retake/remove, scan loading, and report rendering controller.
- `frontend/js/diagnosis-history.js`: Diagnosis History filters, symptom comparison, observation notes, and follow-up photo logs.
- `frontend/js/rescue.js`: Guided Plant Rescue Mode playbooks, checklist persistence, and one-click reminder conversion.
- `frontend/js/plant-library.js`: Searchable Plant Library with pet-safety filters, species care sheets, and Add-to-Garden flow.
- `frontend/js/growth-journal.js`: Growth Tracker SVG height/leaf/care-completion charts, interactive before-and-after photo slider, calendar-browsable Digital Journal, and PDF export trigger.
- `frontend/js/community.js`: Authenticated Gardening Community discussions, photos, helpful votes, comments, and Knowledge Centre guides.
- `frontend/js/main.js`: Application bootstrap wiring all modules on `DOMContentLoaded`.
- `frontend/assets/icons/floracare-mark.svg`: Minimalist botanical brand mark and favicon.
- `frontend/assets/images/`: Editorial botanical photographs (`hero-garden.jpg`, `care-studio.jpg`, `plant-doctor-leaf.jpg`, `community-greenhouse.jpg`) and archival vector plates.

### `backend/` — Python, FastAPI & Database Layer
- `backend/app/main.py`: FastAPI factory, lifespan context manager (creates DB tables, starts/stops scheduler, disposes engine), strict CORS middleware, server-side protected page guards, `/api/v1` router mount, and static frontend mounting.
- `backend/app/core/config.py`: Pydantic Settings resolving paths relative to the project root, managing runtime secrets/cookie settings, and defaulting to async SQLite while supporting `postgresql+asyncpg://`.
- `backend/app/core/database.py`: SQLAlchemy 2.0 `create_async_engine`, `AsyncSessionLocal`, `Base` declarative class, `init_db()`, additive column migrations, SQLite WAL + foreign-key pragmas, and PostgreSQL `pool_pre_ping`.
- `backend/app/core/security.py`: Argon2id password hashing/verification, SHA-256 session & reset token digests, and Origin + Double-Submit CSRF verification.
- `backend/app/api/deps.py`: `require_csrf`, `get_optional_session`, `get_current_session`, and `get_current_user` dependencies.
- `backend/app/api/v1/router.py`, `health.py`, `auth.py`, `users.py`, `plants.py`, `care_tasks.py`, `notifications.py`, `plant_doctor.py`, `rescue.py`, `plant_library.py`, `growth_journal.py`, `community.py`, `dashboard.py`: Versioned REST routers across all core & advanced modules.
- `backend/app/models/`: SQLAlchemy ORM models (`user.py`, `plant.py`, `notification.py`, `diagnosis.py`, `rescue.py`, `journal.py`, `community.py`).
- `backend/app/schemas/`: Pydantic v2 request/response contracts (`health.py`, `auth.py`, `user.py`, `plant.py`, `notification.py`, `plant_doctor.py`, `modules.py`).
- `backend/app/services/`: Business logic (`auth_service.py`, `user_service.py`, `plant_service.py`, `recurrence.py`, `schedule_intelligence.py`, `notification_service.py`, `plant_doctor_service.py`, `rescue_service.py`, `care_intelligence.py`, `plant_library_service.py`, `growth_journal_service.py`, `community_service.py`, `dashboard_service.py`, `weather_service.py`, `email_service.py`, `scheduler.py`).
- `backend/app/data/plant_library.json`: Curated species dataset with ASPCA-verified pet safety records.
- `backend/app/utils/images.py`: Shared Pillow validation, EXIF-stripping, WebP conversion, and path-safe cleanup helpers.
- `backend/migrations/`: Alembic schema migrations directory for smooth SQLite-to-PostgreSQL evolution.
- `backend/data/`: Local git-ignored SQLite database storage, sanitized avatar/plant/diagnosis/community uploads, and dev mail outbox.
- `backend/tests/`: Automated pytest suite (`test_health.py`, `test_auth_and_users.py`, `test_garden_and_plants.py`, `test_reminders_and_notifications.py`, `test_plant_doctor.py`, `test_advanced_modules.py`).

### `ai/` — Disease Detection & Training Workspace
- `ai/configs/baseline.yaml` & `disease_knowledge.json`: PyTorch training config and botanical symptom/solution knowledge base.
- `ai/data/plantvillage/` & `ai/data/real_world_val/`: Dataset separation enforcing real-world smartphone validation alongside PlantVillage experiments.
- `ai/models/checkpoints/`: Saved `.pt` weights, `class_indices.json`, `model_metadata.json`, `evaluation_report.json`, and `splits_manifest.json`.
- `ai/training/` (`split_dataset.py`, `train.py`, `calibrate.py`, `evaluate.py`): Leakage-free splitting, 2-stage MobileNetV3/EfficientNet training, temperature calibration, and precision/recall/F1/confusion matrix evaluation.
- `ai/inference/` (`architecture.py`, `preprocessing.py`, `quality.py`, `predictor.py`, `explainer.py`): Image quality gating, calibrated PyTorch inference with OOD/uncertainty abstention, and bounded plain-language explanation.
