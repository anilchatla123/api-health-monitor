![Real-Time API Health Monitor Banner](assets/banner.jpg)

# Real-Time API Health Monitor

A real-time API & service uptime monitoring app built with **Python**, **FastAPI**, **asyncio**, **httpx**, **WebSockets**, **SQLAlchemy (SQLite)**, **Telegram Bot Alerts**, and **pytest**.

## Live Dashboard

![Live Dark-Mode Dashboard](assets/dashboard.png)

## System Architecture

![System Architecture Diagram](assets/architecture.jpg)

## Features
- **Concurrent Health Checks:** Pings all monitored URLs in parallel using `httpx.AsyncClient` and `asyncio.gather`.
- **Live Real-Time Dashboard:** Streams status, HTTP codes, latency, and uptime percentage over **WebSockets** with zero page reloads.
- **Telegram Outage & Recovery Alerts:** Detects state transitions (`UP → DOWN` and `DOWN → UP`) and sends instant notifications via Telegram Bot API without alert spam.
- **Persistent Storage:** Saves monitored services and check history in **SQLite** via **SQLAlchemy 2.0** (survives server restarts).
- **Uptime % Tracking & History API:** Computes real-time uptime percentages and exposes `/history` for past checks.
- **Input Validation & Error Handling:** Validates URLs with **Pydantic** (`HttpUrl`), blocks duplicates (`409`), handles network timeouts gracefully.
- **Automated Tests:** Offline unit/integration test suite using **pytest** and mocked async HTTP checks.

## Telegram Outage & Recovery Alerts

![Telegram Outage and Recovery Alerts](assets/telegram-alerts.jpg)

## Tech Stack
- **Backend:** Python 3.11+, FastAPI, Uvicorn, httpx, asyncio, Pydantic
- **Real-Time & Alerts:** WebSockets, Telegram Bot API, python-dotenv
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

## Enable Telegram Alerts (Optional)
1. Copy `.env.example` to `.env`:
   ```bash
   copy .env.example .env   # Windows
   cp .env.example .env     # Mac / Linux
   ```
2. Create a bot with **@BotFather** on Telegram to get `TELEGRAM_BOT_TOKEN`.
3. Send one message to your bot, then open `https://api.telegram.org/bot<TOKEN>/getUpdates` to copy your `chat.id` as `TELEGRAM_CHAT_ID`.
4. Add both values to `.env` and restart `uvicorn`.
5. Test delivery from Swagger UI (`/docs` → `POST /alerts/test`).

## Run Tests
```bash
pytest -v
```