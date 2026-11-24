#!/usr/bin/env python3
import argparse
import csv
import json
import math
import random
from collections import Counter
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]

parser = argparse.ArgumentParser(
    description="Generate a reproducible Zipf request sequence."
)
parser.add_argument("--requests", type=int, default=10000)
parser.add_argument("--alpha", type=float, default=0.8)
parser.add_argument("--seed", type=int, default=42)
args = parser.parse_args()

if args.requests < 1:
    parser.error("--requests must be positive")

if not math.isfinite(args.alpha) or args.alpha <= 0:
    parser.error("--alpha must be a positive finite number")

catalog_path = PROJECT / "workload" / "catalog.json"
catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
catalog.sort(key=lambda item: item["id"])

if not catalog:
    parser.error("The catalog is empty; generate content first.")

# Object 1 has popularity rank 1, object 2 rank 2, and so on.
weights = [
    1 / (rank ** args.alpha)
    for rank in range(1, len(catalog) + 1)
]

rng = random.Random(args.seed)
requests = rng.choices(
    catalog,
    weights=weights,
    k=args.requests,
)

output = PROJECT / "workload" / (
    f"zipf-a{args.alpha:g}-n{args.requests}-s{args.seed}.csv"
)

with output.open("w", newline="", encoding="utf-8") as handle:
    writer = csv.writer(handle)
    writer.writerow([
        "request_id", "object_id", "path", "expected_bytes"
    ])

    for request_id, item in enumerate(requests, start=1):
        writer.writerow([
            request_id,
            item["id"],
            item["path"],
            item["size_bytes"],
        ])

counts = Counter(item["id"] for item in requests)

print(f"Catalog objects: {len(catalog)}")
print(f"Generated requests: {len(requests)}")
print(f"Zipf alpha: {args.alpha}")
print(f"Random seed: {args.seed}")
print(f"Distinct objects selected: {len(counts)}")
print("Five most requested objects:")

for object_id, count in counts.most_common(5):
    print(f"  Object {object_id}: {count} requests")

print(f"Saved: {output}")
