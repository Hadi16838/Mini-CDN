#!/usr/bin/env python3
import argparse
import csv
import math
import statistics
import time
from http.client import HTTPConnection, HTTPException
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]

parser = argparse.ArgumentParser()
parser.add_argument("--input", required=True)
parser.add_argument("--host", default="cdn.test")
parser.add_argument("--limit", type=int, default=100)
parser.add_argument("--output", required=True)
parser.add_argument("--run-id", required=True)
args = parser.parse_args()

if args.limit < 1:
    parser.error("--limit must be positive")


def project_path(value):
    path = Path(value)
    return path if path.is_absolute() else PROJECT / path


with project_path(args.input).open(newline="") as handle:
    requests = list(csv.DictReader(handle))[:args.limit]

if not requests:
    parser.error("The input has no requests.")

# Validate the input before starting any downloads.
for item in requests:
    if not item["path"].startswith("/catalog/"):
        parser.error("Unexpected object path in input.")
    if int(item["expected_bytes"]) < 1:
        parser.error("Invalid expected byte count.")

output = project_path(args.output)
output.parent.mkdir(parents=True, exist_ok=True)

fields = [
    "request_id", "path", "host", "server_ip",
    "status", "bytes", "expected_bytes", "edge", "cache",
    "connect_ms", "total_ms", "ok", "error",
]

successful_times = []
successful_hits = 0
cache_responses = 0
failures = 0

# Exclusive creation protects existing results from being overwritten.
with output.open("x", newline="", encoding="utf-8") as handle:
    writer = csv.DictWriter(handle, fieldnames=fields)
    writer.writeheader()

    for index, item in enumerate(requests, start=1):
        record = {
            "request_id": item["request_id"],
            "path": item["path"],
            "host": args.host,
            "server_ip": "",
            "status": 0,
            "bytes": 0,
            "expected_bytes": int(item["expected_bytes"]),
            "edge": "",
            "cache": "",
            "connect_ms": "",
            "total_ms": "",
            "ok": 0,
            "error": "",
        }

        connection = HTTPConnection(args.host, 80, timeout=5)
        start = time.perf_counter()

        try:
            connection.connect()
            record["connect_ms"] = round(
                (time.perf_counter() - start) * 1000, 3
            )
            record["server_ip"] = connection.sock.getpeername()[0]

            connection.request(
                "GET",
                item["path"],
                headers={
                    "Connection": "close",
                    "Accept-Encoding": "identity",
                    "X-CDN-Run": args.run_id,
                },
            )
            response = connection.getresponse()

            record["status"] = response.status
            record["edge"] = response.getheader("X-Edge", "")
            record["cache"] = response.getheader("X-Cache", "")

            while True:
                chunk = response.read(65536)
                if not chunk:
                    break
                record["bytes"] += len(chunk)

            if response.status != 200:
                record["error"] = f"HTTP {response.status}"
            elif record["bytes"] != record["expected_bytes"]:
                record["error"] = "Downloaded size does not match"
            else:
                record["ok"] = 1

        except (OSError, HTTPException) as error:
            record["error"] = f"{type(error).__name__}: {error}"

        finally:
            record["total_ms"] = round(
                (time.perf_counter() - start) * 1000, 3
            )
            connection.close()

        writer.writerow(record)
        handle.flush()

        if record["ok"]:
            successful_times.append(record["total_ms"])
            if record["cache"]:
                cache_responses += 1
            if record["cache"] == "HIT":
                successful_hits += 1
        else:
            failures += 1

        if index % 10 == 0 or index == len(requests):
            print(
                f"Completed {index}/{len(requests)} | "
                f"Failures: {failures}",
                flush=True,
            )

print(f"\nSuccessful: {len(successful_times)}")
print(f"Failed: {failures}")

if successful_times:
    ordered = sorted(successful_times)
    p95 = ordered[math.ceil(0.95 * len(ordered)) - 1]
    print(f"Successful-request p50: "
          f"{statistics.median(ordered):.2f} ms")
    print(f"Successful-request p95: {p95:.2f} ms")

if cache_responses:
    ratio = 100 * successful_hits / cache_responses
    print(f"Cache HIT ratio among successful cache responses: "
          f"{ratio:.2f}%")
else:
    print("Cache HIT ratio: N/A")

print(f"Saved results: {output}")
