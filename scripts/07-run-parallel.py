#!/usr/bin/env python3
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import statistics
import subprocess
import sys
import time

parser = argparse.ArgumentParser()
parser.add_argument("--input", required=True)
parser.add_argument("--host", required=True)
parser.add_argument("--run-id", required=True)
parser.add_argument("--output-dir", required=True)
parser.add_argument("--workers", type=int, default=8)
args = parser.parse_args()

project = Path(__file__).resolve().parent.parent
source = (project / args.input).resolve()
output = (project / args.output_dir).resolve()
runner = project / "scripts/06-run-workload.py"

with source.open(newline="") as handle:
    reader = csv.DictReader(handle)
    input_fields = reader.fieldnames
    requests = list(reader)

if not requests or args.workers < 1:
    parser.error("Workload must be nonempty and workers must be positive.")

# Refuse to overwrite an earlier experiment.
output.mkdir(parents=True, exist_ok=False)
workers = min(args.workers, len(requests))
processes, handles, result_files = [], [], []
started = time.monotonic()

metadata = {
    "run_id": args.run_id,
    "host": args.host,
    "workers": workers,
    "requests": len(requests),
    "input": str(source),
    "input_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
}
(output / "metadata.json").write_text(json.dumps(metadata, indent=2))

try:
    for number in range(workers):
        shard = requests[number::workers]
        input_file = output / f"input-{number}.csv"
        result_file = output / f"worker-{number}.csv"

        with input_file.open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=input_fields)
            writer.writeheader()
            writer.writerows(shard)

        log = (output / f"worker-{number}.log").open("w")
        handles.append(log)
        result_files.append(result_file)

        processes.append(subprocess.Popen(
            [
                sys.executable, str(runner),
                "--input", str(input_file),
                "--host", args.host,
                "--limit", str(len(shard)),
                "--run-id", args.run_id,
                "--output", str(result_file),
            ],
            cwd=project,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        ))

    print(f"Started {len(requests)} requests with {workers} workers.",
          flush=True)

    next_update = 0
    while any(process.poll() is None for process in processes):
        elapsed = time.monotonic() - started
        if elapsed >= next_update:
            completed = 0
            for path in result_files:
                if path.exists():
                    with path.open(newline="") as handle:
                        completed += sum(1 for _ in csv.DictReader(handle))
            print(f"Recorded {completed}/{len(requests)} | "
                  f"Elapsed {elapsed:.0f}s", flush=True)
            next_update = elapsed + 10
        time.sleep(1)

    if any(process.returncode != 0 for process in processes):
        raise SystemExit(
            f"A worker failed. Check worker-*.log inside {output}"
        )
finally:
    for process in processes:
        if process.poll() is None:
            process.terminate()
    for process in processes:
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
    for handle in handles:
        handle.close()

rows = []
output_fields = None
for path in result_files:
    with path.open(newline="") as handle:
        reader = csv.DictReader(handle)
        output_fields = reader.fieldnames
        rows.extend(reader)

if sorted(row["request_id"] for row in rows) != sorted(
        row["request_id"] for row in requests):
    raise SystemExit("Result request IDs do not match the input workload.")

rows.sort(key=lambda row: int(row["request_id"]))
with (output / "requests.csv").open("x", newline="") as handle:
    writer = csv.DictWriter(handle, fieldnames=output_fields)
    writer.writeheader()
    writer.writerows(rows)

successful = [row for row in rows if row["ok"] in ("1", "True", "true")]
times = sorted(float(row["total_ms"]) for row in successful)
cache_rows = [row for row in successful if row["cache"].strip()]
hits = sum(row["cache"].strip().upper() == "HIT" for row in cache_rows)

summary = {
    **metadata,
    "successful": len(successful),
    "failed": len(rows) - len(successful),
    "p50_ms": statistics.median(times) if times else None,
    "p95_ms": times[math.ceil(0.95 * len(times)) - 1] if times else None,
    "cache_hits": hits,
    "successful_cache_responses": len(cache_rows),
    "cache_hit_ratio_pct": (
        100 * hits / len(cache_rows) if cache_rows else None
    ),
    "elapsed_seconds": round(time.monotonic() - started, 2),
}
(output / "summary.json").write_text(json.dumps(summary, indent=2))

print(json.dumps(summary, indent=2))
print(f"Combined results: {output / 'requests.csv'}")
