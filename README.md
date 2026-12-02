# FLORACARE — Intelligent Plant Care, Disease Screening & Botanical Journal Platform

**FLORACARE** is an end-to-end botanical care, garden management, and leaf disease screening platform built with **HTML5 / CSS3 / Vanilla JavaScript (ES Modules)** on the frontend, **Python / FastAPI / async SQLAlchemy** on the backend, and a **PyTorch** leaf pathology pipeline.

---

## Core Features

- **Authentication & Private Profiles**
  - Registration, login, logout, password reset workflow, profile editing, and avatar uploads.
  - Password hashing with **Argon2id** (`argon2-cffi`), `HttpOnly` cookie sessions, Origin/Referer + Double-Submit CSRF protection, and strict per-user data isolation.
- **My Garden & Plant Profiles**
  - Full plant collection CRUD with WebP photo uploads, search/filtering, sorting, pot size (`small`, `medium`, `large`), sunlight/soil metadata, soil moisture notes, and per-plant detail pages.
- **Smart Care Calendar & Notifications**
  - Supports watering, fertilizing, pruning, repotting, soil inspection, pest inspection, leaf cleaning, sunlight checks, seasonal maintenance, misting, inspection, and custom activities.
  - Daily, weekly, monthly, and custom recurrence schedules with timezone-aware next-due calculation, condition-based adaptation (`soil_still_wet`, `wilting_dry`, `pest_spotted`, `yellowing_leaves`), browser/push notification hooks, and **APScheduler** background checks locally.
- **Care Intelligence, Weather & Plant Library**
  - Contextual care recommendations combining species baselines, environment, pot size, recent health history, and **Open-Meteo** live 3-day forecasts (no weather API key required).
  - Searchable **14-species Plant Library** and horticultural Knowledge Centre guides.
- **AI Plant Doctor & Diagnosis History**
  - Deterministic leaf image quality gate (resolution, Laplacian sharpness, brightness, contrast, botanical foliage detection) using Pillow + NumPy.
  - Modular **PyTorch** classifiers (`mobilenet_v3_large`, `mobilenet_v3_small`, `efficientnet_b0`) with temperature-scaling calibration, out-of-distribution/uncertainty abstention, decoupled botanical explanations, filterable scan history, observation notes, and follow-up photos.
- **Guided Plant Rescue Mode**
  - **8 structured recovery playbooks** with persisted step checklists and one-click conversion into scheduled reminders.
- **Growth Tracker, Digital Journal & PDF Export**
  - Quantitative height/leaf measurements, journal entries with calendar browsing, interactive Before/After photo comparison, and downloadable PDF history reports via **fpdf2**.
- **Community & Contact**
  - Authenticated discussion feed supporting topic filters (`question`, `care_tip`, `recovery_story`, `plant_swap`, `pest_help`), photo uploads, replies, helpful votes, and persistent contact form handling.

---

## Tech Stack

- **Frontend**: HTML5, CSS3, Vanilla ES Modules (zero frontend frameworks)
- **Backend**: Python 3.12, FastAPI, Uvicorn, Pydantic v2, APScheduler, `argon2-cffi`, `fpdf2`, `httpx`
- **Database**: Async SQLAlchemy 2.0 + Alembic (`aiosqlite` for local SQLite, `asyncpg` for PostgreSQL)
- **AI / Computer Vision**: Pillow, NumPy (runtime quality gate); PyTorch, `torchvision`, scikit-learn (local model training & disease classification via `requirements-ai.txt`)
- **Weather API**: Open-Meteo

---

## Local Development Quickstart

1. **Create and activate a virtual environment**, then install dependencies:

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS / Linux:      source .venv/bin/activate

# Standard web app runtime:
pip install -r requirements.txt

# Or install full PyTorch AI training/inference + pytest suite:
pip install -r requirements-ai.txt
```

2. *(Optional)* Copy `.env.example` to `.env`:

```bash
cp .env.example .env
```

3. **Run the FastAPI server**:

```bash
python -m uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

4. Open `http://127.0.0.1:8000` in your browser and register at `http://127.0.0.1:8000/pages/register.html`.

5. **Run the test suite**:

```bash
python -m pytest -v
```

---

## Project Structure

```text
floracare/
├── api/
│   └── index.py             # Vercel Python ASGI entrypoint
├── backend/
│   ├── app/
│   │   ├── api/v1/          # FastAPI versioned endpoints
│   │   ├── core/            # Settings, database normalization, security & CSRF
│   │   ├── data/            # Curated 14-species botanical library JSON
│   │   ├── models/          # SQLAlchemy 2.0 ORM models
│   │   ├── schemas/         # Pydantic v2 schemas
│   │   ├── services/        # Care intelligence, rescue, weather, PDF, scheduler
│   │   └── main.py          # App factory, protected page routes & static mount
│   ├── migrations/          # Alembic migrations directory
│   └── tests/               # Pytest automated test suite
├── frontend/
│   ├── pages/               # Public & protected HTML5 application pages
│   ├── js/                  # Modular Vanilla ES Modules
│   ├── css/                 # Botanical design system stylesheets
│   ├── assets/              # Editorial botanical images & SVG marks
│   └── sw.js                # Service worker for optional Web Push
├── ai/
│   ├── configs/             # Baseline config & disease knowledge base
│   ├── inference/           # Quality gate, optional PyTorch predictor, explainer
│   ├── training/            # Leakage-free dataset split, training, calibration
│   └── models/checkpoints/  # Local trained weights directory
├── docs/
│   ├── architecture.md      # Detailed subsystem & file guide
│   └── ci-workflow.yml      # Optional GitHub Actions CI template (place in .github/workflows/ci.yml)
├── .github/                 # GitHub issue & PR templates
├── requirements.txt         # Lean runtime & Vercel deployment dependencies
├── requirements-ai.txt      # Full PyTorch ML + pytest dependencies
├── vercel.json              # Vercel serverless routing & bundle exclusions
└── .vercelignore            # Files excluded from Vercel build context
```

---

## License

Released under the [MIT License](LICENSE).
