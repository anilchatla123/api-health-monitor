import asyncio
import os
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from pydantic import BaseModel, HttpUrl
from sqlalchemy import case, desc, func

from alerts import format_alert_message, is_telegram_configured, send_telegram_alert
from database import CheckLog, Service, SessionLocal, init_db

BASE_DIR = Path(__file__).parent
CHECK_INTERVAL_SECONDS = int(os.getenv("CHECK_INTERVAL_SECONDS", "15"))

# Connected WebSocket clients for live updates
clients: set[WebSocket] = set()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="API Health Monitor", version="1.1.0", lifespan=lifespan)


class ServiceCreate(BaseModel):
    url: HttpUrl


async def check_url_async(client: httpx.AsyncClient, service_id: int, url: str) -> dict:
    """Ping a single URL asynchronously and return its health result."""
    start = time.perf_counter()

    try:
        response = await client.get(url)
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        status = "UP" if response.status_code < 400 else "DOWN"

        return {
            "service_id": service_id,
            "url": url,
            "status": status,
            "status_code": response.status_code,
            "latency_ms": latency_ms,
            "error": None,
        }
    except httpx.RequestError as exc:
        latency_ms = round((time.perf_counter() - start) * 1000, 2)

        return {
            "service_id": service_id,
            "url": url,
            "status": "DOWN",
            "status_code": None,
            "latency_ms": latency_ms,
            "error": str(exc) or exc.__class__.__name__,
        }


async def check_all_async() -> dict:
    """Check all saved URLs concurrently, save logs to SQLite, and send transition alerts."""
    checked_at = datetime.now(timezone.utc)

    with SessionLocal() as db:
        service_rows = [(s.id, s.url) for s in db.query(Service).order_by(Service.id).all()]

    if not service_rows:
        return {
            "checked_at": checked_at.isoformat(),
            "total": 0,
            "up": 0,
            "down": 0,
            "avg_latency_ms": 0.0,
            "results": [],
        }

    async with httpx.AsyncClient(timeout=5.0, follow_redirects=True) as client:
        raw_results = await asyncio.gather(
            *(check_url_async(client, sid, url) for sid, url in service_rows)
        )

    uptime_map: dict[int, float] = {}
    pending_alerts: list[str] = []

    with SessionLocal() as db:
        existing_ids = {s.id for s in db.query(Service.id).all()}

        # Fetch each service's previous latest status to detect UP <-> DOWN transitions
        latest_subq = (
            db.query(CheckLog.service_id, func.max(CheckLog.id).label("max_id"))
            .group_by(CheckLog.service_id)
            .subquery()
        )
        prev_rows = (
            db.query(CheckLog.service_id, CheckLog.status)
            .join(latest_subq, CheckLog.id == latest_subq.c.max_id)
            .all()
        )
        prev_status_map = {sid: status for sid, status in prev_rows}

        for item in raw_results:
            sid = item["service_id"]
            if sid not in existing_ids:
                continue

            prev_status = prev_status_map.get(sid)
            if prev_status is not None and prev_status != item["status"]:
                pending_alerts.append(
                    format_alert_message(
                        url=item["url"],
                        prev_status=prev_status,
                        curr_status=item["status"],
                        status_code=item["status_code"],
                        latency_ms=item["latency_ms"],
                        error=item["error"],
                        checked_at=checked_at,
                    )
                )

            db.add(
                CheckLog(
                    service_id=sid,
                    status=item["status"],
                    status_code=item["status_code"],
                    latency_ms=item["latency_ms"],
                    error=item["error"],
                    checked_at=checked_at,
                )
            )
        db.commit()

        stats = (
            db.query(
                CheckLog.service_id,
                func.count(CheckLog.id),
                func.sum(case((CheckLog.status == "UP", 1), else_=0)),
            )
            .group_by(CheckLog.service_id)
            .all()
        )
        for sid, total_checks, up_checks in stats:
            uptime_map[sid] = round((up_checks / total_checks) * 100, 1) if total_checks else 0.0

    # Send Telegram alerts after closing DB session so HTTP calls never block SQLite
    if pending_alerts:
        await asyncio.gather(*(send_telegram_alert(msg) for msg in pending_alerts))

    results = [
        {
            "url": item["url"],
            "status": item["status"],
            "status_code": item["status_code"],
            "latency_ms": item["latency_ms"],
            "uptime_pct": uptime_map.get(item["service_id"], 0.0),
            "error": item["error"],
        }
        for item in raw_results
    ]

    up_count = sum(1 for r in results if r["status"] == "UP")
    down_count = len(results) - up_count
    avg_latency = round(sum(r["latency_ms"] for r in results) / len(results), 2)

    return {
        "checked_at": checked_at.isoformat(),
        "total": len(results),
        "up": up_count,
        "down": down_count,
        "avg_latency_ms": avg_latency,
        "results": results,
    }


async def broadcast_now() -> None:
    """Push fresh status immediately to all connected browser tabs."""
    if not clients:
        return
    snapshot = await check_all_async()
    disconnected: list[WebSocket] = []
    for ws in list(clients):
        try:
            await ws.send_json(snapshot)
        except Exception:
            disconnected.append(ws)
    for ws in disconnected:
        clients.discard(ws)


@app.get("/")
def dashboard() -> FileResponse:
    return FileResponse(BASE_DIR / "index.html")


@app.get("/health")
def health() -> dict:
    with SessionLocal() as db:
        count = db.query(Service).count()
    return {
        "message": "API Health Monitor is running",
        "total_services": count,
        "alerts_enabled": is_telegram_configured(),
        "check_interval_seconds": CHECK_INTERVAL_SECONDS,
    }


@app.post("/alerts/test")
async def test_telegram_alert() -> dict:
    """Send a test message to verify Telegram bot configuration."""
    if not is_telegram_configured():
        raise HTTPException(
            status_code=400,
            detail="Telegram alerts are not configured. Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env.",
        )

    sent = await send_telegram_alert("✅ API Health Monitor test alert: Telegram integration is working!")
    if not sent:
        raise HTTPException(status_code=502, detail="Failed to deliver Telegram alert. Check your token and chat ID.")

    return {"message": "Test alert sent to Telegram"}


@app.get("/services")
def list_services() -> dict:
    with SessionLocal() as db:
        urls = [s.url for s in db.query(Service).order_by(Service.id).all()]
    return {"services": urls}


@app.post("/services", status_code=201)
async def add_service(payload: ServiceCreate) -> dict:
    url = str(payload.url).rstrip("/")
    with SessionLocal() as db:
        exists = db.query(Service).filter(Service.url == url).first()
        if exists:
            raise HTTPException(status_code=409, detail="Service already exists")

        db.add(Service(url=url))
        db.commit()
        total = db.query(Service).count()

    await broadcast_now()
    return {"message": "Service added", "url": url, "total_services": total}


@app.delete("/services")
async def delete_service(url: str) -> dict:
    cleaned = url.rstrip("/")
    with SessionLocal() as db:
        service = db.query(Service).filter(Service.url == cleaned).first()
        if not service:
            raise HTTPException(status_code=404, detail="Service not found")

        db.delete(service)
        db.commit()
        total = db.query(Service).count()

    await broadcast_now()
    return {"message": "Service removed", "url": cleaned, "total_services": total}


@app.get("/check")
async def check_all_services() -> dict:
    return await check_all_async()


@app.get("/history")
def get_history(
    url: str | None = None,
    limit: int = Query(default=20, ge=1, le=200),
) -> dict:
    """Return recent health check logs saved in SQLite."""
    with SessionLocal() as db:
        query = db.query(CheckLog, Service.url).join(Service, CheckLog.service_id == Service.id)
        if url:
            query = query.filter(Service.url == url.rstrip("/"))
        rows = query.order_by(desc(CheckLog.checked_at), desc(CheckLog.id)).limit(limit).all()

    history = [
        {
            "url": service_url,
            "status": log.status,
            "status_code": log.status_code,
            "latency_ms": log.latency_ms,
            "error": log.error,
            "checked_at": log.checked_at.isoformat(),
        }
        for log, service_url in rows
    ]
    return {"count": len(history), "history": history}


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    await websocket.accept()
    clients.add(websocket)

    try:
        while True:
            snapshot = await check_all_async()
            await websocket.send_json(snapshot)
            await asyncio.sleep(CHECK_INTERVAL_SECONDS)
    except WebSocketDisconnect:
        pass
    finally:
        clients.discard(websocket)