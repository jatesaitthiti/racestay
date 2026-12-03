#!/usr/bin/env python3
"""RaceStay build — single source of truth → static HTML.

Reads data/events.json and regenerates the two auto-scrolling marquees on the
home page: an events marquee (sorted by soonest upcoming date) and a cities
marquee. Each marquee duplicates its cards into two groups so the CSS animation
can loop seamlessly. Run from the site root:

    python3 build/build.py

It only rewrites the regions between the marker comments below; the hero,
teasers, newsletter and everything else stay untouched. Idempotent.
"""
import json
import re
import sys
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parent))
import event_pages
import city_pages
from rollover import roll_all
from th_names import place_th
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "events.json"
INDEX = ROOT / "index.html"
TODAY = date.today()

# Sport name shown in the colored band — full words in each language, never abbreviated (same as the nav).
SPORT_CODE = {"road": ("วิ่งถนน", "ROAD"), "trail": ("วิ่งเทรล", "TRAIL"), "tri": ("ไตรกีฬา", "TRIATHLON"),
              "bike": ("จักรยาน", "CYCLING"), "hyrox": ("ไฮรอกซ์", "HYROX")}

EVENTS_START, EVENTS_END = "<!-- EVENTS:START -->", "<!-- EVENTS:END -->"
CITIES_START, CITIES_END = "<!-- CITIES:START -->", "<!-- CITIES:END -->"
FEATURE_START, FEATURE_END = "<!-- FEATURE:START -->", "<!-- FEATURE:END -->"
FEATURE_KIND = {"road": ("วิ่งถนน", "Road race"), "trail": ("วิ่งเทรล", "Trail race"), "tri": ("ไตรกีฬา", "Triathlon"),
                "bike": ("จักรยาน", "Cycling"), "hyrox": ("ไฮรอกซ์", "HYROX")}


def short_date(label: str) -> str:
    """Drop the trailing year so the cover shows a compact date (e.g. '28–29 NOV')."""
    import re
    return re.sub(r"\s*\d{4}\s*$", "", label).strip()


def upcoming_days(ev: dict) -> int:
    """Days until the event's next occurrence (wraps to next year if already past).
    Events whose next date isn't announced yet (dateTba) sort last."""
    if ev.get("dateTba"):
        return 10**6
    _, m, d = (int(x) for x in ev["date"].split("-"))
    def mk(y):
        try:
            return date(y, m, d)
        except ValueError:
            return date(y, m, 1)
    occ = mk(TODAY.year)
    if occ < TODAY:
        occ = mk(TODAY.year + 1)
    return (occ - TODAY).days


def event_card(ev: dict) -> str:
    sport = ev["sport"]
    if sport not in SPORT_CODE:
        raise SystemExit(f"Unknown sport '{sport}' for event '{ev['slug']}'")
    th, en = SPORT_CODE[sport]
    return (
        f'        <a class="evcard" href="{ev["slug"]}.html" data-sport="{sport}">\n'
        f'          <div class="dcover s-{sport}">\n'
        f'            <span class="sp" data-th="{th}" data-en="{en}">{th}</span>\n'
        f'            <span class="dd">{short_date(ev["dateLabel"])}</span>\n'
        f'          </div>\n'
        f'          <div class="dbody">\n'
        f'            <h3>{ev["name"]}</h3>\n'
        f'            <div class="desc" data-th="{ev["blurbTh"]}" data-en="{ev["blurbEn"]}">{ev["blurbTh"]}</div>\n'
        f'          </div>\n'
        f'        </a>'
    )


def city_card(c: dict, i: int) -> str:
    return (
        f'        <a class="mqcity" href="{c["slug"]}.html">\n'
        f'          <span class="ix">{i:02d}</span>\n'
        f'          <h3 data-th="{place_th(c["name"])}" data-en="{c["name"]}">{place_th(c["name"])}</h3>\n'
        f'          <div class="desc" data-th="{c["blurbTh"]}" data-en="{c["blurbEn"]}">{c["blurbTh"]}</div>\n'
        f'          <span class="go btn ghost" data-th="ดูเมือง" data-en="View city">ดูเมือง</span>\n'
        f'        </a>'
    )


def marquee_body(cards: list) -> str:
    """Two identical groups (second hidden from assistive tech) for a seamless loop."""
    block = "\n".join(cards)
    g1 = f'      <div class="mq-group">\n{block}\n      </div>'
    g2 = f'      <div class="mq-group" aria-hidden="true" inert>\n{block}\n      </div>'
    return "\n" + g1 + "\n" + g2 + "\n    "


def splice(html: str, start: str, end: str, body: str) -> str:
    try:
        s = html.index(start) + len(start)
        e = html.index(end)
    except ValueError:
        raise SystemExit(f"Could not find markers {start} … {end} in index.html")
    if e < s:
        raise SystemExit(f"Markers out of order: {start} … {end}")
    return html[:s] + body + html[e:]


# section headings: the label above names the section, the heading says what the reader gets
HEADINGS = {
    "events": lambda n: (f"{n} งาน พร้อมที่พักใกล้จุดสตาร์ท", f"{n} events, each with stays near the start"),
    "cities": lambda n: (f"{n} เมือง รู้ก่อนว่าควรพักย่านไหน", f"{n} cities, and where to stay in each"),
}


def set_heading(html: str, key: str, n: int) -> str:
    th, en = HEADINGS[key](n)
    new = f'<h2 data-count="{key}" data-th="{th}" data-en="{en}">{th}</h2>'
    html, k = re.subn(rf'<h2 data-count="{key}"[^>]*>.*?</h2>', new, html, count=1)
    if k != 1:
        raise SystemExit(f'Could not find <h2 data-count="{key}"> in index.html')
    return html


def featured_event(events, start_from=""):
    """Home-page highlight: the soonest dated event flagged `featured` on or after `featureFrom` (events.json);
    else the soonest dated event on or after it."""
    dated = [e for e in events if not e.get("dateTba") and e.get("detail") and e["date"] >= start_from]
    pool = [e for e in dated if e.get("featured")] or dated
    return min(pool, key=upcoming_days)


def nearest_stay(ev):
    """Nearest curated hotel to the start, as (th, en) text, from data/hotels and the cached walks."""
    f = ROOT / "data" / "hotels" / f'{ev["slug"]}.json'
    if not f.exists():
        return None
    data = json.loads(f.read_text(encoding="utf-8"))
    hotels = data.get("hotels") or []
    venue = data.get("near") or ev["detail"]
    if not hotels:
        return None
    def far(h):
        w = event_pages.walk(h, venue["lat"], venue["lng"])
        return (w["m"], w["s"]) if w else (event_pages.metres(venue["lat"], venue["lng"], h["lat"], h["lng"]), None)
    m, s = min((far(h) for h in hotels), key=lambda x: x[0])
    d_th, d_en = event_pages.dist_text(m)
    if s is not None and s <= event_pages.WALK_MAX_S:
        mins = max(1, round(s / 60))
        return f"{d_th} · เดิน {mins} นาที", f"{d_en} · {mins}-min walk"
    return f"{d_th} ตามถนน", f"{d_en} by road"


def first_start(ev):
    """Earliest published start time, e.g. ('04:00', '04:00') or ('13 ธ.ค. · 03:30', '13 Dec · 03:30'); None if unpublished."""
    best = None
    for x in ev["detail"]["distances"]:
        day, times = event_pages.parse(x.get("time"))
        if not times:
            continue
        key = (event_pages.daymonths(day)[0] if day else (0, 0)), min(times, key=event_pages.mins)
        k = (key[0], event_pages.mins(key[1]))
        if best is None or k < best[0]:
            best = (k, day, key[1])
    if not best:
        return None
    _, day, t = best
    if not day:
        return t, t
    d, mon = day.split(" ")
    i = [m.upper() for m in event_pages.EN_MONTH].index(mon)
    return f"{d} {event_pages.TH_MON[i]} · {t}", f"{d} {event_pages.EN_MONTH[i]} · {t}"


def feature_card(ev):
    d = ev["detail"]
    k_th, k_en = FEATURE_KIND[ev["sport"]]
    km = " / ".join(x["km"] for x in d["distances"])
    start_th, start_en = place_th(d["start"]), d["start"]
    rows = [("วันแข่ง", "Date", ev["dateLabel"], ev["dateLabel"]),
            ("สถานที่", "Venue", start_th, start_en),
            ("ระยะ", "Distances", f"{km} กม.", f"{km} km")]
    near = nearest_stay(ev)
    if near:
        rows.append(("ที่พักใกล้สุด", "Nearest stay", near[0], near[1]))
    fs = first_start(ev)
    rows.append(("ปล่อยตัวแรก", "First start", fs[0], fs[1]) if fs else ("เวลาปล่อยตัว", "Start time", "รอยืนยัน", "TBA"))
    def b(th, en):
        return f'<b>{th}</b>' if th == en else f'<b data-th="{th}" data-en="{en}">{th}</b>'
    rowx = "".join(f'      <div class="rowx"><span data-th="{lt}" data-en="{le}">{lt}</span>{b(vt, ve)}</div>\n' for lt, le, vt, ve in rows)
    return (f'  <a class="feature" href="{ev["slug"]}.html">\n'
            f'    <div class="fl">\n'
            f'      <div class="k" data-th="งานเด่นประจำเดือน · {k_th}" data-en="Featured · {k_en}">งานเด่นประจำเดือน · {k_th}</div>\n'
            f'      <h2>{ev["name"]}</h2>\n'
            f'      <p data-th="{ev["blurbTh"]}" data-en="{ev["blurbEn"]}">{ev["blurbTh"]}</p>\n'
            f'      <span class="btn on-dark" data-th="ดูรายละเอียดงาน →" data-en="View race details →">ดูรายละเอียดงาน →</span>\n'
            f'    </div>\n'
            f'    <div class="fr">\n{rowx}    </div>\n'
            f'  </a>')


def main() -> int:
    data = json.loads(DATA.read_text(encoding="utf-8"))
    data["events"] = roll_all(data["events"], TODAY)  # finished races show their next edition (or TBA)
    events = sorted(data["events"], key=upcoming_days)
    cities = data.get("cities", [])

    html = INDEX.read_text(encoding="utf-8")
    html = splice(html, EVENTS_START, EVENTS_END, marquee_body([event_card(e) for e in events]))
    html = splice(html, CITIES_START, CITIES_END, marquee_body([city_card(c, i) for i, c in enumerate(cities, 1)]))
    feat = featured_event(events, data.get("featureFrom", ""))
    html = splice(html, FEATURE_START, FEATURE_END, "\n" + feature_card(feat) + "\n")
    html = set_heading(html, "events", len(events))
    html = set_heading(html, "cities", len(cities))

    INDEX.write_text(html, encoding="utf-8")
    made = event_pages.render_all(data["events"])
    synced = city_pages.sync(data["events"], upcoming_days)
    if synced:
        print(f"✓ city pages synced: {', '.join(synced)}")
    if made:
        print(f"✓ detail pages generated: {', '.join(made)}")
    print(f"✓ featured: {feat['slug']}")
    print(f"✓ index.html rebuilt — {len(events)} events, {len(cities)} cities (marquees x2 copies)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
