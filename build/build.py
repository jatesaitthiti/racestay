#!/usr/bin/env python3
"""RaceStay build — single source of truth → static HTML.

Reads data/events.json and regenerates the home page: the events marquee
(sorted by soonest upcoming date, cards duplicated into two groups so the CSS
animation loops seamlessly), the featured event, and the 12-month calendar
(rolling from the build month, plus a "date TBA" tab). Run from the site root:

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
CAL_START, CAL_END = "<!-- CALENDAR:START -->", "<!-- CALENDAR:END -->"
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


# ---------- home calendar: 12 rolling months as tabs + one panel per month, plus a "date TBA" tab
TH_MONTH_FULL = ["มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน", "กรกฎาคม", "สิงหาคม",
                 "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม"]
EN_MONTH_FULL = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
                 "October", "November", "December"]
CITY_LINKS = ["Bangkok", "Chiang Mai", "Phuket", "Chonburi", "Khon Kaen", "Buriram", "Nakhon Ratchasima"]


def bi(tag: str, th: str, en: str, attrs: str = "") -> str:
    if th == en:
        return f"<{tag}{attrs}>{th}</{tag}>"
    return f'<{tag}{attrs} data-th="{th}" data-en="{en}">{th}</{tag}>'


def cal_days(ev: dict):
    """(sort day, day-cell text, cross-month end as (th, en) or None) from dateLabel, e.g. '8–10 JAN 2027'."""
    lab = ev.get("dateLabel", "")
    start = int(ev["date"][8:10])
    m = re.match(r"\s*(\d+)\s*([A-Z]{3})?\s*[–-]\s*(\d+)\s*([A-Z]{3})?", lab)
    if not m:
        return start, str(start), None
    d1, mon1, d2, mon2 = m.groups()
    start = int(d1)
    if mon1 and mon2 and mon1 != mon2:  # crosses into the next month
        i = [x.upper() for x in event_pages.EN_MONTH].index(mon2)
        return start, d1, (f"ถึง {d2} {event_pages.TH_MON[i]}", f"to {d2} {event_pages.EN_MONTH[i]}")
    return start, f"{d1}–{d2}", None


def cal_row(ev: dict, tba: bool = False) -> str:
    sp_th, sp_en = FEATURE_KIND[ev["sport"]]
    city_th, city_en = place_th(ev["city"]), ev["city"]
    meta_th, meta_en = f"{sp_th}ที่{city_th}", f"{sp_en} in {city_en}"
    if tba:
        mo = int(ev["date"][5:7])  # the stored date may be the last or a provisional edition: name the month only
        day = bi("span", event_pages.TH_MON[mo-1], event_pages.EN_MONTH[mo-1])
        meta_th += f" ปกติจัดช่วง {event_pages.TH_MON[mo-1]}"
        meta_en += f", usually in {event_pages.EN_MONTH[mo-1]}"
    else:
        _, day, until = cal_days(ev)
        if until:
            meta_th += f" {until[0]}"
            meta_en += f", {until[1]}"
    return (f'        <a class="crow" href="{ev["slug"]}.html"><span class="cd">{day}</span>'
            f'<span class="cm"><b>{ev["name"]}</b><span class="cx"><i class="dot" data-s="{ev["sport"]}"></i>'
            f'{bi("span", meta_th, meta_en)}</span></span></a>')


def calendar_body(events: list) -> str:
    months = [((TODAY.year * 12 + TODAY.month - 1 + k) // 12, (TODAY.month - 1 + k) % 12 + 1) for k in range(12)]
    by = {ym: [] for ym in months}
    for ev in events:
        if ev.get("dateTba"):
            continue
        ym = (int(ev["date"][:4]), int(ev["date"][5:7]))
        if ym in by:
            by[ym].append(ev)
    tba = sorted((e for e in events if e.get("dateTba")), key=lambda e: e["date"][5:])
    sel = next((ym for ym in months if by[ym]), months[0])
    tabs, panels = [], []
    for y, mo in months:
        L = sorted(by[(y, mo)], key=lambda e: (cal_days(e)[0], e["name"]))
        key = f"{y}-{mo:02d}"
        on = (y, mo) == sel
        dots = "".join(f'<i class="dot" data-s="{e["sport"]}"></i>' for e in L) or '<i class="dash"></i>'
        th_m, en_m = event_pages.TH_MON[mo - 1], event_pages.EN_MONTH[mo - 1]
        yr = f'<span class="ty">{y}</span>' if (mo == 1 or (y, mo) == months[0]) else '<span class="ty" aria-hidden="true">&nbsp;</span>'
        n = len(L)
        aria_th = f"{TH_MONTH_FULL[mo-1]} {y}, {n} งาน" if n else f"{TH_MONTH_FULL[mo-1]} {y}, ยังไม่มีงาน"
        aria_en = f"{EN_MONTH_FULL[mo-1]} {y}, {n} event{'s' if n != 1 else ''}" if n else f"{EN_MONTH_FULL[mo-1]} {y}, no events yet"
        cls = "mtab" + (" off" if not n else "")
        tm = bi("span", th_m, en_m, ' class="tm"')
        tabs.append(f'      <button class="{cls}" type="button" role="tab" id="mt-{key}" data-ym="{key}" aria-controls="mp-{key}" '
                    f'aria-selected="{"true" if on else "false"}" tabindex="{"0" if on else "-1"}" '
                    f'data-th-aria="{aria_th}" data-en-aria="{aria_en}" aria-label="{aria_th}">'
                    f'{yr}{tm}<span class="dots" aria-hidden="true">{dots}</span>'
                    f'<span class="tc" aria-hidden="true">{n}</span></button>')
        head = (f'{bi("b", f"{TH_MONTH_FULL[mo-1]} {y}", f"{EN_MONTH_FULL[mo-1]} {y}")}'
                f'{bi("span", f"{n} งาน", f"{n} event" + ("s" if n != 1 else "")) if n else ""}')
        rows = "\n".join(cal_row(e) for e in L) if L else \
            '        ' + bi("p", "ยังไม่มีงานที่ประกาศวันในเดือนนี้", "No events with a confirmed date this month yet", ' class="none"')
        panels.append(f'    <div class="mpanel" role="tabpanel" id="mp-{key}" aria-labelledby="mt-{key}"{"" if on else " hidden"}>\n'
                      f'      <div class="mlh">{head}</div>\n      <div class="mgrid">\n{rows}\n      </div>\n    </div>')
    if tba:
        n = len(tba)
        tm = bi("span", "รอวัน", "TBA", ' class="tm"')
        tdots = "".join(f'<i class="dot" data-s="{e["sport"]}"></i>' for e in tba)
        tabs.append(f'      <button class="mtab tba" type="button" role="tab" id="mt-tba" data-ym="tba" aria-controls="mp-tba" aria-selected="false" tabindex="-1" '
                    f'data-th-aria="รอประกาศวัน, {n} งาน" data-en-aria="Date TBA, {n} events" aria-label="รอประกาศวัน, {n} งาน">'
                    f'<span class="ty" aria-hidden="true">&nbsp;</span>{tm}'
                    f'<span class="dots" aria-hidden="true">{tdots}</span>'
                    f'<span class="tc" aria-hidden="true">{n}</span></button>')
        rows = "\n".join(cal_row(e, tba=True) for e in tba)
        panels.append(f'    <div class="mpanel" role="tabpanel" id="mp-tba" aria-labelledby="mt-tba" hidden>\n'
                      f'      <div class="mlh">{bi("b", "รอประกาศวัน", "Date TBA")}'
                      f'{bi("span", "จัดทุกปี แต่รอบหน้ายังไม่ประกาศวันแข่ง", "Held every year; next date not announced yet")}</div>\n'
                      f'      <div class="mgrid">\n{rows}\n      </div>\n    </div>')
    legend = "".join(f'<span><i class="dot" data-s="{k}"></i>{bi("span", th, en)}</span>' for k, (th, en) in FEATURE_KIND.items())
    links = "".join(f'<a href="city-{c.lower().replace(" ", "-")}.html" data-th="{place_th(c)}" data-en="{c}">{place_th(c)}</a>' for c in CITY_LINKS)
    return ("\n  <div class=\"cal\">\n"
            f'    <div class="mtabs" role="tablist" data-th-aria="เลือกเดือน" data-en-aria="Choose a month" aria-label="เลือกเดือน">\n' + "\n".join(tabs) + "\n    </div>\n"
            f'    <div class="legend" aria-hidden="true">{legend}</div>\n' + "\n".join(panels) + "\n  </div>\n"
            f'  <nav class="citylinks" data-th-aria="ดูตามเมือง" data-en-aria="Browse by city" aria-label="ดูตามเมือง">'
            f'{bi("span", "หรือดูตามเมือง", "Or browse by city")}{links}</nav>\n  ')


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
        return f"{d_th} เดิน {mins} นาที", f"{d_en}, a {mins}-min walk"
    return f"{d_th} ตามถนน", f"{d_en} by road"


def first_start(ev):
    """Earliest published start time, e.g. ('04:00', '04:00') or ('13 ธ.ค. 03:30', '13 Dec 03:30'); None if unpublished."""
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
    return f"{d} {event_pages.TH_MON[i]} {t}", f"{d} {event_pages.EN_MONTH[i]} {t}"


def feature_card(ev):
    d = ev["detail"]
    k_th, k_en = FEATURE_KIND[ev["sport"]]
    km_th, km_en = event_pages.km_line(d["distances"])
    start_th, start_en = place_th(d["start"]), d["start"]
    rows = [("วันแข่ง", "Date", ev["dateLabel"], ev["dateLabel"]),
            ("สถานที่", "Venue", start_th, start_en),
            ("ระยะ", "Distances", km_th, km_en)]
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
            f'      <div class="k" data-th="งาน{k_th}เด่นประจำเดือน" data-en="Featured {k_en.lower() if k_en != "HYROX" else k_en}">งาน{k_th}เด่นประจำเดือน</div>\n'
            f'      <h2>{ev["name"]}</h2>\n'
            f'      <p data-th="{ev["blurbTh"]}" data-en="{ev["blurbEn"]}">{ev["blurbTh"]}</p>\n'
            f'      <span class="btn on-dark" data-th="ดูรายละเอียดงาน" data-en="View race details">ดูรายละเอียดงาน</span>\n'
            f'    </div>\n'
            f'    <div class="fr">\n{rowx}    </div>\n'
            f'  </a>')


def main() -> int:
    data = json.loads(DATA.read_text(encoding="utf-8"))
    data["events"] = roll_all(data["events"], TODAY)  # finished races show their next edition (or TBA)
    events = sorted(data["events"], key=upcoming_days)

    html = INDEX.read_text(encoding="utf-8")
    html = splice(html, EVENTS_START, EVENTS_END, marquee_body([event_card(e) for e in events]))
    html = splice(html, CAL_START, CAL_END, calendar_body(data["events"]))
    feat = featured_event(events, data.get("featureFrom", ""))
    html = splice(html, FEATURE_START, FEATURE_END, "\n" + feature_card(feat) + "\n")
    html = set_heading(html, "events", len(events))

    INDEX.write_text(html, encoding="utf-8")
    made = event_pages.render_all(data["events"])
    synced = city_pages.sync(data["events"], upcoming_days)
    if synced:
        print(f"✓ city pages synced: {', '.join(synced)}")
    if made:
        print(f"✓ detail pages generated: {', '.join(made)}")
    print(f"✓ featured: {feat['slug']}")
    print(f"index.html rebuilt: {len(events)} events (marquee x2 copies) + 12-month calendar")
    return 0


if __name__ == "__main__":
    sys.exit(main())
