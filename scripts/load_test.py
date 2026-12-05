"""Small repeatable HTTP load probe for the local gateway or ingress."""

from __future__ import annotations

import argparse
import statistics
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.error import HTTPError, URLError
from urllib.request import urlopen


def request(url: str) -> tuple[float, int]:
    started = time.perf_counter()
    try:
        with urlopen(url, timeout=20) as response:
            response.read()
            return time.perf_counter() - started, response.status
    except HTTPError as error:
        return time.perf_counter() - started, error.code
    except URLError:
        return time.perf_counter() - started, 0


def percentile(values: list[float], quantile: float) -> float:
    values.sort()
    return values[min(len(values) - 1, int((len(values) - 1) * quantile))]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:8080/")
    parser.add_argument("--requests", type=int, default=120)
    parser.add_argument("--concurrency", type=int, default=12)
    args = parser.parse_args()
    start = time.perf_counter()
    results: list[tuple[float, int]] = []
    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        futures = [pool.submit(request, args.url) for _ in range(args.requests)]
        for future in as_completed(futures):
            results.append(future.result())
    elapsed = time.perf_counter() - start
    latencies = [duration for duration, _ in results]
    codes: dict[int, int] = {}
    for _, status in results:
        codes[status] = codes.get(status, 0) + 1
    print(f"url={args.url} requests={len(results)} concurrency={args.concurrency}")
    print(f"elapsed_seconds={elapsed:.3f} throughput_rps={len(results) / elapsed:.2f}")
    print(f"latency_ms_p50={statistics.median(latencies) * 1000:.1f} p95={percentile(latencies, .95) * 1000:.1f}")
    print(f"http_status_counts={codes}")
    return 0 if all(200 <= status < 400 for status in codes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
