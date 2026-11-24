#!/usr/bin/env python3
import json
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
CONTENT = PROJECT / "origin" / "content" / "catalog"
WORKLOAD = PROJECT / "workload"

OBJECT_COUNT = 1000
OBJECT_BYTES = 100 * 1024  # 100 KiB

CONTENT.mkdir(parents=True, exist_ok=True)
WORKLOAD.mkdir(parents=True, exist_ok=True)

manifest = []

for number in range(1, OBJECT_COUNT + 1):
    if number % 2:
        filename = f"object-{number:04d}.svg"
        color = f"#{(number * 7919) % 0x1000000:06x}"

        content = (
            '<svg xmlns="http://www.w3.org/2000/svg" '
            'width="640" height="360">'
            f'<rect width="640" height="360" fill="{color}"/>'
            '<text x="30" y="180" fill="white" font-size="32">'
            f'Mini CDN object {number}'
            '</text></svg>\n'
        )
    else:
        filename = f"object-{number:04d}.js"
        content = (
            f"// Synthetic Mini CDN benchmark object {number}\n"
            f"console.log('Mini CDN object {number}');\n"
        )

    payload = content.encode("utf-8")

    if len(payload) > OBJECT_BYTES:
        raise ValueError(f"{filename} exceeds the target size")

    # Trailing whitespace keeps both SVG and JavaScript valid.
    payload += b" " * (OBJECT_BYTES - len(payload))

    destination = CONTENT / filename
    destination.write_bytes(payload)

    manifest.append({
        "id": number,
        "path": f"/catalog/{filename}",
        "size_bytes": len(payload),
    })

manifest_path = WORKLOAD / "catalog.json"
manifest_path.write_text(
    json.dumps(manifest, indent=2) + "\n",
    encoding="utf-8",
)

total_bytes = sum(item["size_bytes"] for item in manifest)

print(f"Created {len(manifest)} objects")
print(f"Each object: {OBJECT_BYTES} bytes")
print(f"Total content: {total_bytes / (1024 * 1024):.2f} MiB")
print(f"Content directory: {CONTENT}")
print(f"Manifest: {manifest_path}")
