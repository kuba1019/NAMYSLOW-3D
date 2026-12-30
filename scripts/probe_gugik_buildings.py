#!/usr/bin/env python3
"""Probe the Namyslow county WFS and cache real building footprints when GeoJSON is supported."""
import json, os, sys, time, urllib.parse, urllib.request, xml.etree.ElementTree as ET

BASE = "https://services.gugik.gov.pl/cgi-bin/1606"
BBOX = "17.690,51.060,17.752,51.092"
HEADERS = {"User-Agent": "Namyslow3D/1.0 (public GUGiK WFS data)", "Accept": "application/xml,application/json"}
def get(params, timeout=90):
    url = BASE + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return response.read()

print("Requesting WFS GetCapabilities...", flush=True)
raw = get({"service":"WFS","request":"GetCapabilities","version":"2.0.0"})
root = ET.fromstring(raw)
names = []
for node in root.iter():
    if node.tag.rsplit("}",1)[-1] == "FeatureType":
        name = next((c.text for c in node if c.tag.rsplit("}",1)[-1] == "Name" and c.text), None)
        if name: names.append(name)
print("Feature types:", json.dumps(names, ensure_ascii=False), flush=True)
candidates = [n for n in names if any(k in n.lower() for k in ("budyn", "building", "egib"))]
if not candidates:
    raise SystemExit("No building feature type discovered; no data was written.")
errors=[]
for typename in candidates:
    for version in ("2.0.0","1.1.0"):
        params = {"service":"WFS","request":"GetFeature","version":version,
                  "typeNames" if version=="2.0.0" else "typeName":typename,
                  "srsName":"EPSG:4326","bbox":BBOX+",EPSG:4326",
                  "outputFormat":"application/json"}
        try:
            print("Trying GeoJSON:", typename, version, flush=True)
            payload = json.loads(get(params, 180))
            features = payload.get("features")
            if not isinstance(features,list):
                raise ValueError("GeoJSON response has no features array")
            out={"source":"GUGiK WFS 1606","typename":typename,"version":version,
                 "bbox":BBOX,"generatedAt":time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime()),
                 "type":"FeatureCollection","features":features}
            os.makedirs("data",exist_ok=True)
            tmp="data/namyslow-gugik-buildings.geojson.tmp"
            with open(tmp,"w",encoding="utf-8") as f: json.dump(out,f,ensure_ascii=False,separators=(",",":"))
            os.replace(tmp,"data/namyslow-gugik-buildings.geojson")
            types={}
            for feature in features:
                geom=(feature.get("geometry") or {}).get("type","null")
                types[geom]=types.get(geom,0)+1
            props=list((features[0].get("properties") or {}).keys()) if features else []
            print("SUCCESS: features=",len(features),"geometry=",types,"property_names=",props,flush=True)
            if not features: raise SystemExit("WFS returned zero buildings for Namyslow bbox.")
            sys.exit(0)
        except SystemExit: raise
        except Exception as exc:
            errors.append(f"{typename} {version}: {exc}")
            print("Attempt failed:",repr(exc),flush=True)
raise SystemExit("Could not retrieve building GeoJSON. " + " | ".join(errors[-6:]))
