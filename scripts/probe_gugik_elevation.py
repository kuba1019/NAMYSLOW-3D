#!/usr/bin/env python3
"""Inspect official GUGiK elevation download and index services for Namyslow."""
import json, os, time, urllib.request, urllib.parse, xml.etree.ElementTree as ET

SERVICES = {
    "NMPT_WCS_ASCII": ("WCS", "https://mapy.geoportal.gov.pl/wss/service/PZGIK/NMPT/GRID1/WCS/DigitalSurfaceModel", "1.0.0"),
    "NMT_WCS_ASCII": ("WCS", "https://mapy.geoportal.gov.pl/wss/service/PZGIK/NMT/GRID1/WCS/DigitalTerrainModel", "1.0.0"),
    "NMT_WCS_TIFF": ("WCS", "https://mapy.geoportal.gov.pl/wss/service/PZGIK/NMT/GRID1/WCS/DigitalTerrainModelFormatTIFF", "1.0.0"),
    "NMT_WFS_SHEETS": ("WFS", "https://mapy.geoportal.gov.pl/wss/service/PZGIK/NumerycznyModelTerenuEVRF2007/WFS/Skorowidze", "1.1.0"),
    "NMPT_WFS_SHEETS_EVRF": ("WFS", "https://mapy.geoportal.gov.pl/wss/service/PZGIK/NumerycznyModelPokryciaTerenuEVRF2007/WFS/Skorowidze", "1.1.0"),
    "NMPT_WMS_SHEETS": ("WMS", "https://mapy.geoportal.gov.pl/wss/service/PZGIK/NMPT/WMS/SkorowidzeWUkladzieEVRF2007", "1.3.0"),
}
HEADERS = {"User-Agent": "Namyslow3D/1.2 (official GUGiK metadata probe)", "Accept": "application/xml,text/xml,*/*"}

def local(tag):
    return tag.rsplit("}", 1)[-1].split(":")[-1].lower()

def request(url, params):
    full = url + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(full, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=12) as response:
        return response.status, response.headers.get("Content-Type", ""), response.read()

def extract(root, service):
    found = []
    accepted = {
        "wcs": {"coverageoffering", "coverage"},
        "wfs": {"featuretype"},
        "wms": {"layer"},
    }[service.lower()]
    for node in root.iter():
        if local(node.tag) not in accepted:
            continue
        item = {}
        for child in node.iter():
            key = local(child.tag)
            if key in {"name", "title", "label", "abstract", "nativeformat", "supportedcrs", "supportedformat", "defaultcrs", "srs"} and child.text:
                item.setdefault(key, []).append(child.text.strip())
        if item:
            found.append(item)
    return found

result = {"generatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "services": {}}
for name, (kind, url, version) in SERVICES.items():
    print("Inspecting " + name, flush=True)
    try:
        status, ctype, raw = request(url, {"SERVICE": kind, "REQUEST": "GetCapabilities", "VERSION": version})
        root = ET.fromstring(raw)
        items = extract(root, kind)
        result["services"][name] = {
            "url": url, "service": kind, "httpStatus": status,
            "contentType": ctype, "bytes": len(raw), "root": local(root.tag),
            "items": items
        }
        print(name + ": parsed " + str(len(items)) + " entries", flush=True)
    except Exception as error:
        result["services"][name] = {"url": url, "service": kind, "error": str(error)}
        print(name + " ERROR: " + str(error), flush=True)

has_metadata = any(item.get("items") for item in result["services"].values())
result["status"] = "metadata_available" if has_metadata else "unavailable_from_github_runner"
result["diagnostic"] = None if has_metadata else "All configured official GUGiK endpoints timed out or failed from this GitHub Actions runner; no layer names or download URLs were guessed."
os.makedirs("data", exist_ok=True)
with open("data/namyslow-elevation-wcs.json", "w", encoding="utf-8") as f:
    json.dump(result, f, ensure_ascii=False, indent=2)
print(("Official elevation service index saved." if has_metadata else "Diagnostic saved; official GUGiK endpoints are currently unreachable from this runner."), flush=True)
