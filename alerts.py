import os
from datetime import datetime

import httpx
from dotenv import load_dotenv

load_dotenv()


def get_telegram_config() -> tuple[str | None, str | None]:
    """Read Telegram bot credentials from environment variables."""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip() or None
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip() or None
    return token, chat_id


def is_telegram_configured() -> bool:
    """Return True when both Telegram token and chat ID are set."""
    token, chat_id = get_telegram_config()
    return bool(token and chat_id)


def format_alert_message(
    url: str,
    prev_status: str,
    curr_status: str,
    status_code: int | None,
    latency_ms: float,
    error: str | None,
    checked_at: datetime,
) -> str:
    """Build a clear Telegram alert message for a service status transition."""
    ts = checked_at.strftime("%Y-%m-%d %H:%M:%S UTC")

    if curr_status == "DOWN":
        reason = error or f"HTTP {status_code}"
        return (
            f"🚨 SERVICE DOWN\n"
            f"URL: {url}\n"
            f"Change: {prev_status} → {curr_status}\n"
            f"Reason: {reason}\n"
            f"Latency: {latency_ms} ms\n"
            f"Time: {ts}"
        )

    return (
        f"✅ SERVICE RECOVERED\n"
        f"URL: {url}\n"
        f"Change: {prev_status} → {curr_status}\n"
        f"Status Code: {status_code}\n"
        f"Latency: {latency_ms} ms\n"
        f"Time: {ts}"
    )


async def send_telegram_alert(message: str) -> bool:
    """Send a Telegram message via Bot API. Returns True if delivered."""
    token, chat_id = get_telegram_config()
    if not token or not chat_id:
        return False

    api_url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": message,
        "disable_web_page_preview": True,
    }

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.post(api_url, json=payload)
        if response.status_code != 200:
            print(f"[Telegram Alert] Failed with HTTP {response.status_code}")
            return False
        return True
    except httpx.RequestError as exc:
        print(f"[Telegram Alert] Request error: {exc.__class__.__name__}")
        return False