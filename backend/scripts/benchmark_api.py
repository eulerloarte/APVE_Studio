"""Measure read latency of an isolated, seeded APVE API over loopback."""

from __future__ import annotations

import argparse
import json
import math
import statistics
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter
from urllib.parse import urlparse
from urllib.request import urlopen


def percentile(samples: list[float], probability: float) -> float:
    ordered = sorted(samples)
    return ordered[max(0, math.ceil(probability * len(ordered)) - 1)]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url")
    parser.add_argument("--requests", type=int, default=120)
    parser.add_argument("--concurrency", type=int, default=8)
    options = parser.parse_args()
    base_url = str(options.base_url)
    address = urlparse(base_url)
    if (
        address.scheme != "http"
        or address.hostname not in {"127.0.0.1", "::1", "localhost"}
        or address.path not in {"", "/"}
        or address.username is not None
        or address.password is not None
        or address.query
        or address.fragment
        or not 1 <= options.requests <= 500
        or not 1 <= options.concurrency <= 16
    ):
        parser.error("use a loopback URL and bounded concurrency for an isolated APVE runtime")
    endpoints = ("/health/live", "/api/v1/projects", "/api/v1/productions", "/api/v1/registry/resources")

    def call(index: int) -> tuple[str, float, bool]:
        endpoint = endpoints[index % len(endpoints)]
        start = perf_counter()
        try:
            with urlopen(f"{base_url.rstrip('/')}{endpoint}", timeout=8) as response:
                json.loads(response.read())
                success = response.status == 200
        except (ValueError, OSError):
            success = False
        return endpoint, (perf_counter() - start) * 1000, success

    start = perf_counter()
    with ThreadPoolExecutor(max_workers=options.concurrency) as pool:
        samples = list(pool.map(call, range(options.requests)))
    elapsed = perf_counter() - start
    timings = [ms for _, ms, success in samples if success]
    if not timings:
        raise SystemExit("No requests succeeded")
    findings = {
        "successful": len(timings),
        "failed": len(samples) - len(timings),
        "concurrency": options.concurrency,
        "elapsed_seconds": round(elapsed, 3),
        "successful_requests_per_second": round(len(timings) / elapsed, 2),
        "median_ms": round(statistics.median(timings), 2),
        "p95_ms": round(percentile(timings, 0.95), 2),
        "per_endpoint": {
            endpoint: {
                "count": sum(key == endpoint for key, _, _ in samples),
                "failed": sum(key == endpoint and not ok for key, _, ok in samples),
            }
            for endpoint in endpoints
        },
    }
    print(json.dumps(findings, indent=2, ensure_ascii=False))
    if findings["failed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
