#!/usr/bin/env python3
"""Static integrity checks for the Namyslow 3D PWA."""
from __future__ import annotations

import gzip
import json
import re
import subprocess
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
HTML = ROOT / "index.html"
SW = ROOT / "sw.js"
MANIFEST = ROOT / "manifest.webmanifest"
CACHE = ROOT / "data" / "namyslow-osm-v1.json.gz"
EXPECTED_BBOX = "51.060,17.690,51.092,17.752"


class DocumentAudit(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.ids: list[str] = []
        self.local_assets: list[str] = []
        self.inline_scripts: list[str] = []
        self._script_depth = 0
        self._script_external = False
        self._script_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        element_id = values.get("id")
        if element_id:
            self.ids.append(element_id)
        for key in ("src", "href"):
            value = values.get(key)
            if value:
                parsed = urlsplit(value)
                if not parsed.scheme and not parsed.netloc and not value.startswith(("#", "data:", "javascript:")):
                    self.local_assets.append(parsed.path)
        if tag.lower() == "script":
            self._script_depth += 1
            self._script_external = bool(values.get("src"))
            self._script_parts = []

    def handle_data(self, data: str) -> None:
        if self._script_depth and not self._script_external:
            self._script_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "script" and self._script_depth:
            if not self._script_external:
                self.inline_scripts.append("".join(self._script_parts))
            self._script_depth -= 1
            self._script_parts = []


def fail(message: str) -> None:
    print(f"FAIL: {message}")
    sys.exit(1)


def check_js(path: Path) -> None:
    label = path.relative_to(ROOT) if ROOT in path.parents else path.name
    result = subprocess.run(
        ["node", "--check", str(path)],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    if result.returncode:
        fail(f"JavaScript syntax error in {label}:\\n{result.stdout}")
    print(f"OK: JavaScript syntax — {label}")


def main() -> None:
    if not HTML.is_file() or not SW.is_file() or not MANIFEST.is_file():
        fail("Missing one of index.html, sw.js, manifest.webmanifest")

    parser = DocumentAudit()
    parser.feed(HTML.read_text(encoding="utf-8"))
    duplicates = sorted({item for item in parser.ids if parser.ids.count(item) > 1})
    if duplicates:
        fail("Duplicate HTML ids: " + ", ".join(duplicates))
    print(f"OK: HTML parsed; {len(parser.ids)} unique ids")

    if len(parser.inline_scripts) != 1:
        fail(f"Expected one inline application script, found {len(parser.inline_scripts)}")
    with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as handle:
        handle.write(parser.inline_scripts[0])
        inline_path = Path(handle.name)
    try:
        check_js(inline_path)
    finally:
        inline_path.unlink(missing_ok=True)
    check_js(SW)

    js_refs = set(re.findall(r"\$\(['\"]([^'\"]+)['\"]\)", parser.inline_scripts[0]))
    missing_ids = sorted(js_refs - set(parser.ids))
    if missing_ids:
        fail("JavaScript references missing DOM ids: " + ", ".join(missing_ids))
    print(f"OK: DOM id references — {len(js_refs)} found")

    for asset in sorted(set(parser.local_assets)):
        if not asset:
            continue
        target = (ROOT / asset).resolve()
        if ROOT.resolve() not in target.parents and target != ROOT.resolve():
            fail(f"Local asset escapes repository: {asset}")
        if not target.is_file():
            fail(f"Missing local HTML asset: {asset}")
    print(f"OK: local HTML assets — {len(set(parser.local_assets))} checked")

    try:
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    except Exception as exc:
        fail(f"Invalid web manifest JSON: {exc}")
    if not manifest.get("start_url") or not manifest.get("scope") or not manifest.get("icons"):
        fail("Web manifest is missing start_url, scope, or icons")
    print("OK: web manifest")

    sw_text = SW.read_text(encoding="utf-8")
    assets_block = re.search(r"const\s+ASSETS\s*=\s*\[(.*?)\];", sw_text, re.S)
    if not assets_block:
        fail("Service worker ASSETS list not found")
    sw_assets = re.findall(r"['\"]([^'\"]+)['\"]", assets_block.group(1))
    for asset in sw_assets:
        target = (ROOT / asset.removeprefix("./")).resolve()
        if asset.removeprefix("./") in ("", "."):
            if not (ROOT / "index.html").is_file():
                fail("Service worker root document is missing")
        elif not target.is_file():
            fail(f"Service worker precache asset missing: {asset}")
    print(f"OK: service worker precache — {len(sw_assets)} assets")

    if not CACHE.is_file():
        fail("Shared OSM gzip cache is missing")
    try:
        with gzip.open(CACHE, "rt", encoding="utf-8") as handle:
            pack = json.load(handle)
    except Exception as exc:
        fail(f"Shared OSM gzip cache is invalid: {exc}")
    if pack.get("version") != 1 or pack.get("bbox") != EXPECTED_BBOX:
        fail("Shared OSM cache version or BBOX does not match the application")
    tiles = pack.get("tiles")
    if not isinstance(tiles, dict) or len(tiles) < 4:
        fail("Shared OSM cache must contain at least four tile entries")
    if any(not isinstance(value, list) for value in tiles.values()):
        fail("Shared OSM cache contains a non-array tile")
    print(f"OK: shared OSM cache — {len(tiles)} tiles")

    print("PASS: all static application integrity checks completed")


if __name__ == "__main__":
    main()
