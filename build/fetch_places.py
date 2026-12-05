#!/usr/bin/env python3
"""Fetch places to train and recover, per province, from OpenStreetMap (Overpass API).

Writes data/places/{province-slug}.json — run by hand when the lists need a refresh
(not part of build.py, which only reads the saved files):

    python3 build/fetch_places.py              # every province that has an event
    python3 build/fetch_places.py Bangkok Nan  # just these

Categories kept: named parks (with rough area, for "big enough to run in"), named running
tracks (leisure=track, and stadiums tagged sport=running/athletics) and gyms (fitness centres).
Each place also keeps historic / tourism / fee / access / amenity / natural / military when set,
so the build can drop ruins, temples, paid attractions and private grounds. Recovery spots (ice baths, saunas, cold plunges) come only
from data/places/recovery.json (team research, with sources): OSM "saunas" in Thailand are mostly
massage parlours and men's saunas, so they are not fetched.
Data © OpenStreetMap contributors, ODbL — the pages that use it say so.
"""
import json
import math
import sys
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "places"
UA = "static-site-build/1.0"
SERVERS = ["https://maps.mail.ru/osm/tools/overpass/api/interpreter",
           "https://overpass-api.de/api/interpreter",
           "https://overpass.kumi.systems/api/interpreter"]

# ISO 3166-2 codes for the provinces that host an event (English names as in events.json)
ISO = {"Bangkok": "TH-10", "Chiang Mai": "TH-50", "Phuket": "TH-83", "Chonburi": "TH-20", "Khon Kaen": "TH-40",
       "Buriram": "TH-31", "Nakhon Ratchasima": "TH-30", "Songkhla": "TH-90", "Nan": "TH-55", "Ratchaburi": "TH-70",
       "Rayong": "TH-21", "Chanthaburi": "TH-22", "Krabi": "TH-81", "Prachuap Khiri Khan": "TH-77",
       "Nakhon Phanom": "TH-48", "Nong Khai": "TH-43", "Chiang Rai": "TH-57", "Yala": "TH-95", "Saraburi": "TH-19",
       "Trat": "TH-23", "Kanchanaburi": "TH-71"}


def slug(province: str) -> str:
    return province.lower().replace(" ", "-")


def query(iso: str) -> str:
    return f"""[out:json][timeout:180];
area["ISO3166-2"="{iso}"]->.a;
(
  nwr["leisure"="park"]["name"](area.a);
  nwr["leisure"="track"]["name"](area.a);
  nwr["leisure"="fitness_centre"]["name"](area.a);
  nwr["leisure"="sports_centre"]["sport"~"fitness|crossfit|running|athletics"]["name"](area.a);
);
out tags bb;"""


def overpass(q: str) -> dict:
    body = urllib.parse.urlencode({"data": q}).encode()
    last = None
    for attempt in range(8):
        url = SERVERS[attempt % len(SERVERS)]
        try:
            req = urllib.request.Request(url, data=body, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=240) as r:
                raw = r.read()
            if raw[:1] == b"{":
                return json.loads(raw)
            import re as _re  # Overpass error pages carry the reason in <p><strong>
            last = " ".join(_re.findall(rb"<strong[^>]*>(.*?)</strong>", raw)[:2]).decode(errors="replace") or raw[:200]
        except Exception as e:  # busy server, timeout — back off and try the next mirror
            last = e
        time.sleep(15 * (attempt + 1))
    raise RuntimeError(f"Overpass failed: {last}")


def bbox_area(b) -> float:
    """Rough area in m² from the element's bounding box (good enough to tell a big park from a pocket garden)."""
    if not b:
        return 0
    lat = math.radians((b["minlat"] + b["maxlat"]) / 2)
    h = (b["maxlat"] - b["minlat"]) * 111_320
    w = (b["maxlon"] - b["minlon"]) * 111_320 * math.cos(lat)
    return round(h * w)


def category(t: dict) -> str:
    if t.get("leisure") == "park":
        return "park"
    if t.get("leisure") == "track":
        return "track"
    if t.get("leisure") == "sports_centre" and any(x in t.get("sport", "") for x in ("running", "athletics")):
        return "track"  # a stadium with a running track: a place to run, not a gym
    return "gym"


def keep(el: dict) -> dict:
    t = el.get("tags", {})
    b = el.get("bounds")
    if el.get("lat") is not None:
        c = {"lat": el["lat"], "lon": el["lon"]}
    else:  # way / relation: middle of its bounding box
        c = {"lat": (b["minlat"] + b["maxlat"]) / 2, "lon": (b["minlon"] + b["maxlon"]) / 2}
    out = {"osm": f'{el["type"]}/{el["id"]}', "cat": category(t),
           "name": t.get("name:th") or t["name"], "nameEn": t.get("name:en") or t["name"],
           "lat": round(c["lat"], 6), "lng": round(c["lon"], 6)}
    if out["cat"] in ("park", "track"):
        out["area"] = bbox_area(el.get("bounds"))
    for k_in, k_out in (("website", "web"), ("contact:website", "web"), ("opening_hours", "hours"), ("brand", "brand")):
        if t.get(k_in) and k_out not in out:
            out[k_out] = t[k_in]
    if t.get("sport"):
        out["sport"] = t["sport"]
    # tags that tell a real public park from ruins, temples, paid attractions or private grounds (build/places.py filters on them)
    for k in ("historic", "tourism", "fee", "access", "amenity", "natural", "military"):
        if t.get(k):
            out[k] = t[k]
    return out


def main(argv) -> int:
    provinces = argv or list(ISO)
    OUT.mkdir(parents=True, exist_ok=True)
    failed = []
    for p in provinces:
        if p not in ISO:
            raise SystemExit(f"Unknown province '{p}': add its ISO 3166-2 code to ISO")
        try:
            data = overpass(query(ISO[p]))
        except RuntimeError as err:  # keep going; re-run just the failed provinces later
            failed.append(p)
            print(f"✗ {p}: {err}", flush=True)
            continue
        seen, items = set(), []
        for el in data.get("elements", []):
            if "name" not in el.get("tags", {}):
                continue
            if el.get("lat") is None and not el.get("bounds"):
                continue  # no coordinates returned
            it = keep(el)
            key = (it["cat"], it["name"])
            if key in seen:  # the same place mapped twice (node + building)
                continue
            seen.add(key)
            items.append(it)
        items.sort(key=lambda x: (x["cat"], x["name"]))
        doc = {"_comment": "From OpenStreetMap via Overpass — © OpenStreetMap contributors, ODbL. "
                           "Refresh with build/fetch_places.py; do not hand-edit (add recovery spots to recovery.json).",
               "province": p, "fetchedOn": date.today().isoformat(), "places": items}
        (OUT / f"{slug(p)}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        counts = {c: sum(1 for i in items if i["cat"] == c) for c in ("park", "track", "gym")}
        print(f"✓ {p}: {counts}", flush=True)
        time.sleep(3)  # be gentle with the shared servers
    if failed:
        print("Re-run: python3 build/fetch_places.py " + " ".join(repr(x) for x in failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
