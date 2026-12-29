#!/usr/bin/env python3
"""Build a shared, compressed OSM bootstrap cache for Namysłów."""
import gzip
import json
import os
import time
import urllib.error
import urllib.request

SOUTH, WEST, NORTH, EAST = 51.060, 17.690, 51.092, 17.752
CENTER_LAT, CENTER_LON = 51.0755, 17.7222
MID_LAT, MID_LON = (SOUTH + NORTH) / 2, (WEST + EAST) / 2
tiles = [
    [SOUTH, WEST, MID_LAT, MID_LON],
    [SOUTH, MID_LON, MID_LAT, EAST],
    [MID_LAT, WEST, NORTH, MID_LON],
    [MID_LAT, MID_LON, NORTH, EAST],
]
tiles.sort(key=lambda b: (
    ((b[0] + b[2]) / 2 - CENTER_LAT) ** 2
    + (((b[1] + b[3]) / 2 - CENTER_LON) * __import__("math").cos(CENTER_LAT * __import__("math").pi / 180)) ** 2
))
query_template = (
    '[out:json][timeout:25];('
    'way["highway"]({box});way["building"]({box});'
    'way["leisure"~"park|garden|playground"]({box});'
    'way["landuse"~"grass|forest|recreation_ground"]({box});'
    'way["natural"="tree_row"]({box});node["natural"="tree"]({box});'
    'node["highway"~"crossing|traffic_signals|street_lamp|stop|give_way|bus_stop"]({box});'
    'node["amenity"~"bench|waste_basket|bicycle_parking|post_box|vending_machine"]({box});'
    'node["emergency"="fire_hydrant"]({box});node["barrier"="bollard"]({box});'
    ');out geom;'
)
endpoints = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.nchc.org.tw/api/interpreter",
]
headers = {
    "User-Agent": "Namyslow3D-CityCache/1.0 (public OSM data bootstrap)",
    "Content-Type": "text/plain; charset=utf-8",
    "Accept": "application/json",
}
result = {"version": 1, "bbox": "51.060,17.690,51.092,17.752", "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "tiles": {}}
for index, bounds in enumerate(tiles):
    box = ",".join(f"{v:.6f}" for v in bounds)
    query = query_template.format(box=box).encode()
    last_error = None
    elements = None
    for attempt in range(16):
        endpoint = endpoints[attempt % len(endpoints)]
        try:
            request = urllib.request.Request(endpoint, data=query, headers=headers, method="POST")
            with urllib.request.urlopen(request, timeout=240) as response:
                payload = json.loads(response.read())
            elements = payload.get("elements")
            if not isinstance(elements, list):
                raise RuntimeError("Overpass response has no elements array")
            break
        except Exception as exc:
            last_error = exc
            print(f"Tile {index + 1}/4 endpoint {endpoint} attempt {attempt + 1}/16 failed: {exc}", flush=True)
            time.sleep(min(25, 4 + 2 * (attempt % len(endpoints))))
    if elements is None:
        raise SystemExit(f"Could not build tile {index + 1} ({box}): {last_error}")
    result["tiles"][box] = elements
    print(f"Tile {index + 1}/4: {len(elements)} OSM elements", flush=True)

os.makedirs("data", exist_ok=True)
raw = json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
compressed = gzip.compress(raw, compresslevel=8, mtime=0)
if len(compressed) > 90 * 1024 * 1024:
    raise SystemExit(f"Compressed city cache is too large for a safe GitHub commit: {len(compressed)} bytes")
with open("data/namyslow-osm-v1.json.gz", "wb") as handle:
    handle.write(compressed)
print(f"Shared cache written: {len(raw)} bytes JSON, {len(compressed)} bytes gzip", flush=True)
