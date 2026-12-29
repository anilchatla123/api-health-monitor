# Real-Time API Health Monitor

A real-time API & service uptime monitoring app built with **Python**, **FastAPI**, **asyncio**, **httpx**, **WebSockets**, **SQLAlchemy (SQLite)**, and **pytest**.

## Features
- **Concurrent Health Checks:** Pings all monitored URLs in parallel using `httpx.AsyncClient` and `asyncio.gather`.
- **Live Real-Time Dashboard:** Streams status, HTTP codes, latency, and uptime percentage every 5 seconds over **WebSockets** with zero page reloads.
- **Persistent Storage:** Saves monitored services and check history in **SQLite** via **SQLAlchemy 2.0** (survives server restarts).
- **Uptime % Tracking & History API:** Computes real-time uptime percentages and exposes `/history` for past checks.
- **Input Validation & Error Handling:** Validates URLs with **Pydantic** (`HttpUrl`), blocks duplicates (`409`), handles network timeouts gracefully.
- **Automated Tests:** Offline unit/integration test suite using **pytest** and mocked async HTTP checks.

## Tech Stack
- **Backend:** Python 3.11+, FastAPI, Uvicorn, httpx, asyncio, Pydantic
- **Real-Time:** WebSockets
- **Database:** SQLite + SQLAlchemy 2.0
- **Frontend:** HTML, CSS, Vanilla JavaScript
- **Testing:** pytest

## Quick Start
```bash
python -m venv .venv

# Windows
.venv\Scripts\activate
# Mac / Linux
source .venv/bin/activate

pip install -r requirements.txt
uvicorn main:app --reload
```

Open:
- **Live Dashboard:** `http://127.0.0.1:8000`
- **API Docs (Swagger):** `http://127.0.0.1:8000/docs`
- **History JSON:** `http://127.0.0.1:8000/history`

## Run Tests
```bash
pytest -v
```