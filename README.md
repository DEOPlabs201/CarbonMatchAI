# CarbonMatchAI

Agentic AI for upfront embodied carbon assessment from IFC BIM models. Supports both a CLI and a Flask web app with interactive Swagger UI docs.

Specification: [docs/CarbonMatchAI_Technical_Specification_v3.docx](docs/CarbonMatchAI_Technical_Specification_v3.docx)

## Stack

- Python 3.11+, Flask 3, Gunicorn
- IfcOpenShell, Pydantic 2, Pint, HTTPX, Typer

## Layout

```text
carbonmatch/
  ifc/          intake.py  parse.py  quantities.py  materials.py  evidence.py
  epd/          sources.py  schema.py  index.py  loader.py
  rules/        pcr.py  units.py  modules.py  validity.py  tiers.py
  agents/       loop.py  interpret.py  match.py  infer.py  verify.py  schemas.py
  calc/         gwp.py  intervals.py
  audit/        log.py  models.py
  cache/        store.py
  web/          routes.py  jobs.py  openapi.py  templates/  static/
  orchestrate.py  persistence.py  config.py  cli.py  gui.py
scripts/        EPD fetch/build utilities
tests/          unit/  agents/  e2e/  fixtures/
docs/           spec and versioned prompts
data/           local SQLite DB, indexes, reports (gitignored)
```

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Copy `.env.example` to `.env` and set `ANTHROPIC_API_KEY`.

## Run the Web App

```powershell
.\.venv\Scripts\python.exe -m carbonmatch.gui
```

- Web UI: `http://127.0.0.1:5000`
- Swagger UI: `http://127.0.0.1:5000/api/docs`
- OpenAPI JSON: `http://127.0.0.1:5000/api/openapi.json`
- Production server: `gunicorn carbonmatch.gui:app`

Assessments reuse the latest EPD corpus stored in SQLite (`data/carbonmatch.db`). Live EPD fetching runs only when triggered manually via `POST /api/epds/refresh/start` in the background.

## API Overview

| Group | Endpoints |
| --- | --- |
| **Workspaces** | `GET/POST /api/workspaces`, `GET/PATCH/DELETE /api/workspaces/<id>`, `POST /api/workspaces/<id>/ifc` |
| **Assessment** | `POST /api/workspaces/<id>/assess` (`/pause`, `/resume`, `/stop`), `GET /api/workspaces/<id>/status` |
| **Reviews** | `GET /api/workspaces/<id>/reviews?unsaved_first=true&unsaved_only=false`, `POST /api/workspaces/<id>/reviews` |
| **EPDs** | `GET/POST /api/epds`, `PATCH/PUT/DELETE /api/epds/<epd_id>` |
| **EPD Refresh** | `POST /api/epds/refresh/start` (`/pause`, `/resume`, `/stop`), `GET /api/epds/loading` |
| **Exports & History** | `GET /api/workspaces/<id>/runs`, `GET /api/workspaces/<id>/runs/<run_id>`, `GET /api/workspaces/<id>/export/json`, `GET /api/workspaces/<id>/export/csv` |

## CLI

```powershell
# IFC import & review only (no AI calls)
.\.venv\Scripts\python.exe -m carbonmatch.cli tests\fixtures\sydney_office_sample.ifc -o data\sample_report.json

# Full assessment with agents & interactive review
.\.venv\Scripts\python.exe -m carbonmatch.cli analyze tests\fixtures\sydney_office_sample.ifc --debug -o data\assessment_report.json

# Manually refresh local EPD index
.\.venv\Scripts\python.exe scripts\refresh_epds.py
```

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `ANTHROPIC_API_KEY` | unset | Required for AI interpretation/inference |
| `CARBONMATCH_DB_PATH` | `data/carbonmatch.db` | SQLite database location |
| `CARBONMATCH_MAX_IFC_MB` | `500` | Max IFC upload size |
| `CARBONMATCH_MODEL_INTERPRET` | `claude-haiku-5-5` | Material interpretation model |
| `CARBONMATCH_MODEL_INFER` | `claude-opus-5-5` | Analogue selection model |
| `CARBONMATCH_INTERPRET_CONFIDENCE` | `0.65` | Min interpretation confidence |
| `CARBONMATCH_CONFIDENCE_THRESHOLD` | `0.70` | Min estimation confidence |

## Tests & Lint

```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m ruff check carbonmatch tests scripts
```
