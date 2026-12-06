"""Check the two local development health endpoints."""

import json
from urllib.request import ProxyHandler, build_opener

SERVICES = {"web": 3000, "api": 8000}


def main() -> int:
    opener = build_opener(ProxyHandler({}))
    failed = False
    for service, port in SERVICES.items():
        try:
            with opener.open(f"http://127.0.0.1:{port}/health", timeout=5) as response:
                healthy = response.status == 200 and json.load(response) == {
                    "status": "ok",
                    "service": service,
                }
        except (OSError, ValueError):
            healthy = False
        print(f"{service}: {'ok' if healthy else 'health check failed'}")
        failed |= not healthy
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
