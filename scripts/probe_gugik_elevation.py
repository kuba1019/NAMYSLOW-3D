#!/usr/bin/env python3
"""Inspect official GUGiK WCS capabilities for Namyslow elevation products."""
import json, os, time, urllib.request, urllib.parse, xml.etree.ElementTree as ET
SERVICES={
 "NMPT":"https://mapy.geoportal.gov.pl/wss/service/PZGIK/NMPT/GRID1/WCS/DigitalSurfaceModel",
 "NMT":"https://mapy.geoportal.gov.pl/wss/service/PZGIK/NMT/GRID1/WCS/DigitalTerrainModel",
}
HEADERS={"User-Agent":"Namyslow3D/1.1 (GUGiK WCS metadata probe)","Accept":"application/xml,text/xml,*/*"}
def local(tag): return tag.rsplit("}",1)[-1].split(":")[-1].lower()
def request(url,params):
 full=url+"?"+urllib.parse.urlencode(params)
 req=urllib.request.Request(full,headers=HEADERS)
 with urllib.request.urlopen(req,timeout=120) as response:
  return response.status,response.headers.get("Content-Type",""),response.read()
result={"generatedAt":time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime()),"services":{}}
for name,url in SERVICES.items():
 print("Inspecting "+name+": "+url,flush=True)
 try:
  status,ctype,raw=request(url,{"SERVICE":"WCS","REQUEST":"GetCapabilities","VERSION":"1.0.0"})
  root=ET.fromstring(raw); coverages=[]
  for node in root.iter():
   if local(node.tag)=="coverageoffering":
    item={}
    for child in node.iter():
     key=local(child.tag)
     if key in ("name","label","description","nativeformat","supportedcrs","supportedformat") and child.text:
      item.setdefault(key,[]).append(child.text.strip())
    if item: coverages.append(item)
  if not coverages:
   for node in root.iter():
    if local(node.tag) in ("coverage","coverageid","identifier") and node.text:
     coverages.append({"name":[node.text.strip()]})
  result["services"][name]={"url":url,"httpStatus":status,"contentType":ctype,"bytes":len(raw),"coverages":coverages,"root":local(root.tag)}
  print(name+" capabilities parsed; coverages="+str(len(coverages)),flush=True)
 except Exception as error:
  result["services"][name]={"url":url,"error":str(error)}
  print(name+" ERROR: "+str(error),flush=True)
if not any("coverages" in item and item["coverages"] for item in result["services"].values()):
 raise SystemExit("No WCS coverage metadata could be read; refusing to guess coverage identifiers.")
os.makedirs("data",exist_ok=True)
with open("data/namyslow-elevation-wcs.json","w",encoding="utf-8") as f:
 json.dump(result,f,ensure_ascii=False,indent=2)
print("WCS metadata index saved.",flush=True)
