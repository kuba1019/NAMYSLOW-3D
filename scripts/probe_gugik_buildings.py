#!/usr/bin/env python3
"""Download and validate Namyslow building footprints from its actual county WFS."""
import json, os, re, sys, time, urllib.parse, urllib.request, xml.etree.ElementTree as ET
from pyproj import CRS, Transformer

BASE = "https://iegib.namyslow.pl/cgi-bin/namyslow-egib"
BBOX = "17.690,51.060,17.752,51.092"
CRS84 = "urn:ogc:def:crs:OGC::CRS84"
HEADERS = {"User-Agent":"Namyslow3D/1.1 (public county WFS geometry import)","Accept":"application/gml+xml, text/xml, application/xml"}
def get(params, timeout=150):
    url=BASE+"?"+urllib.parse.urlencode(params)
    req=urllib.request.Request(url,headers=HEADERS)
    try:
        with urllib.request.urlopen(req,timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        detail=error.read().decode("utf-8","replace")[:3000]
        raise RuntimeError("WFS HTTP "+str(error.code)+" for "+url+"\\n"+detail) from error
def local(tag): return tag.rsplit("}",1)[-1].split(":")[-1].lower()
def text_nums(s):
    return [float(v) for v in re.split(r"[\s,]+",s.strip()) if v]
def rings_from_feature(feature):
    result=[]
    for node in feature.iter():
        if local(node.tag)!="poslist" or not node.text: continue
        vals=text_nums(node.text)
        dim=int(node.attrib.get("srsDimension") or node.attrib.get("dimension") or 2)
        if dim not in (2,3): dim=2
        if len(vals)<6 or len(vals)%dim: continue
        ring=[[vals[i],vals[i+1]] for i in range(0,len(vals),dim)]
        if len(ring)>=4:
            if ring[0]!=ring[-1]: ring.append(ring[0])
            result.append(ring)
    if result: return result
    for node in feature.iter():
        if local(node.tag)!="coordinates" or not node.text: continue
        ring=[]
        for pair in node.text.strip().split():
            nums=text_nums(pair)
            if len(nums)>=2: ring.append(nums[:2])
        if len(ring)>=4:
            if ring[0]!=ring[-1]: ring.append(ring[0])
            result.append(ring)
    return result
print("WFS endpoint: "+BASE,flush=True)
cap=ET.fromstring(get({"service":"WFS","request":"GetCapabilities","version":"2.0.0"}))
types=[]
for node in cap.iter():
    if local(node.tag)=="featuretype":
        name=next((x.text for x in node if local(x.tag)=="name" and x.text),None)
        if name: types.append(name)
print("Published feature types: "+json.dumps(types,ensure_ascii=False),flush=True)
typename=next((n for n in types if n.lower().endswith("budynki") or "budynki" in n.lower()),None)
if not typename: raise SystemExit("WFS did not publish a building feature type.")
print("Downloading building geometry from "+typename,flush=True)
# Try standards-compliant WFS 2.0 and 1.1 parameter spellings. Keep the
# server's native CRS first; request CRS84 only as a fallback.
attempts=[
 {"service":"WFS","request":"GetFeature","version":"2.0.0","typeNames":typename,"count":"10000"},
 {"service":"WFS","request":"GetFeature","version":"2.0.0","typeNames":typename,"srsName":"EPSG:4326","count":"10000"},
 {"service":"WFS","request":"GetFeature","version":"1.1.0","typeName":typename,"maxFeatures":"10000"},
 {"service":"WFS","request":"GetFeature","version":"1.1.0","typeName":typename,"srsName":"EPSG:4326","maxFeatures":"10000"},
]
raw=None; failures=[]
for params in attempts:
    try:
        raw=get(params,240)
        print("WFS request accepted: "+json.dumps(params),flush=True)
        break
    except Exception as error:
        failures.append(str(error))
        print("WFS variant rejected: "+str(error)[:700],flush=True)
if raw is None:
    raise SystemExit("All WFS GetFeature variants failed: "+" | ".join(failures))
root=ET.fromstring(raw)
# Read the CRS actually declared by the service. This WFS returns coordinates
# in a projected Polish grid; transform them to WGS84 before storing GeoJSON.
srs=next((n.attrib.get("srsName") for n in root.iter() if n.attrib.get("srsName")),None)
if not srs:
    raise SystemExit("WFS response does not declare srsName; refusing to guess the coordinate system.")
try:
    source_crs=CRS.from_user_input(srs)
    transformer=Transformer.from_crs(source_crs,CRS.from_epsg(4326),always_xy=True)
except Exception as error:
    raise SystemExit("Unsupported WFS CRS "+str(srs)+": "+str(error))
print("Declared GML CRS: "+str(srs)+"; parsed CRS: "+source_crs.to_string(),flush=True)
def to_wgs84(rings):
    converted=[]
    for ring in rings:
        out_ring=[]
        for point in ring:
            x,y=point[0],point[1]
            # The county WFS uses GML axis order for its projected CRS.
            # Detect northing/easting order and normalize to always_xy.
            if 5_000_000 <= x <= 6_000_000 and 6_000_000 <= y <= 7_000_000:
                x,y=y,x
            lon,lat=transformer.transform(x,y)
            out_ring.append([lon,lat])
        converted.append(out_ring)
    return converted
features=[]
for feature in root.iter():
    if local(feature.tag) not in ("budynki","building"): continue
    rings=rings_from_feature(feature)
    if not rings: continue
    rings=to_wgs84(rings)
    props={}
    for child in feature:
        if local(child.tag) in ("geometry","geom","geometria"): continue
        if len(child)==0 and child.text:
            props[local(child.tag)]=child.text.strip()
    features.append({"type":"Feature","properties":props,"geometry":{"type":"Polygon","coordinates":rings}})
if not features:
    # Some WFS implementations wrap features in differently named elements; report schema diagnostics.
    names=sorted({local(n.tag) for n in root.iter()})
    raise SystemExit("WFS returned no parsable building polygons. XML element names: "+", ".join(names[:80]))
# Reject coordinates outside the Namyslow request bounds to catch axis-order / CRS mistakes.
# Keep only footprints whose centroid falls inside the actual Namysłów
# city scene bounds. The WFS serves the whole county, not just the town.
west,south,east,north=map(float,BBOX.split(","))
valid=[]
for feature in features:
    ring=feature["geometry"]["coordinates"][0]
    if len(ring)<4: continue
    pts=ring[:-1] if ring[0]==ring[-1] else ring
    cx=sum(p[0] for p in pts)/len(pts)
    cy=sum(p[1] for p in pts)/len(pts)
    if west<=cx<=east and south<=cy<=north:
        valid.append(feature)
if not valid: raise SystemExit("WFS returned no building centroids inside Namysłów city bounds after CRS conversion.")
print("County building features parsed: "+str(len(features))+"; inside Namysłów scene bounds: "+str(len(valid)),flush=True)
out={"type":"FeatureCollection","source":"Powiat namysłowski EGiB WFS","endpoint":BASE,
     "typename":typename,"crs":"OGC:CRS84","sourceCrs":str(source_crs),"bbox":BBOX,
     "generatedAt":time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime()),"features":valid}
os.makedirs("data",exist_ok=True)
tmp="data/namyslow-gugik-buildings.geojson.tmp"
with open(tmp,"w",encoding="utf-8") as handle: json.dump(out,handle,ensure_ascii=False,separators=(",",":"))
os.replace(tmp,"data/namyslow-gugik-buildings.geojson")
print("VALIDATED: "+str(len(valid))+" building polygons; "+str(os.path.getsize("data/namyslow-gugik-buildings.geojson"))+" bytes",flush=True)
