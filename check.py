import time
import httpx


def check_url(url: str, timeout: float = 5.0) -> dict:
    """Ping a single URL and return its health status and latency."""
    start = time.perf_counter()

    try:
        response = httpx.get(url, timeout=timeout, follow_redirects=True)
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        status = "UP" if response.status_code < 400 else "DOWN"

        return {
            "url": url,
            "status": status,
            "status_code": response.status_code,
            "latency_ms": latency_ms,
            "error": None,
        }
    except httpx.RequestError as exc:
        latency_ms = round((time.perf_counter() - start) * 1000, 2)

        return {
            "url": url,
            "status": "DOWN",
            "status_code": None,
            "latency_ms": latency_ms,
            "error": str(exc),
        }


if __name__ == "__main__":
    urls = [
        "https://example.com",
        "https://api.github.com",
        "https://nonexistent.invalid",
    ]

    for url in urls:
        result = check_url(url)
        print(
            f"{result['status']:4} | "
            f"{str(result['status_code'] or 'ERR'):3} | "
            f"{result['latency_ms']:7.2f} ms | "
            f"{result['url']}"
        )
