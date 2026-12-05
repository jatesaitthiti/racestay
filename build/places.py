"""Train & recover lists: places to run, gyms and recovery spots, from data/places/.

- data/places/{province-slug}.json — OpenStreetMap parks, tracks and gyms (build/fetch_places.py)
- data/places/recovery.json — ice bath / cold plunge / recovery studios found by team research, with sources

City pages get a pick within CITY_KM of the province's event venues (biggest parks, gyms and recovery nearest them);
race pages get the same three lists sorted by distance from the start, under the hotel cards.
Nothing here is phone-checked, so the caption says where it comes from and to check hours first.
"""
import html
import json
import math
import re
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLACES = ROOT / "data" / "places"
NEAR_KM = 15          # race pages: list places within this distance of the start
CITY_KM = 30          # city pages: only places within this distance of one of the province's event venues
CITY_N, NEAR_N = 6, 5  # rows per column
MIN_PARK_M2 = 20_000  # bounding box; drops pocket gardens
GENERIC = {"gym", "fitness", "fitness center", "fitness centre", "ฟิตเนส", "ยิม", "sauna", "ซาวน่า", "fitness room",
           "fitness zone", "gym room", "ฟิตเนสกลางแจ้ง", "outdoor fitness", "outdoor gym", "ลานออกกำลังกาย",
           "ลานกีฬา", "เครื่องออกกำลังกาย"}
# leisure=park in Thai OSM also covers ruins, temples, offices and hill forests; these names are never a place to run
NOT_PARK = re.compile(r"^วัด|ปราสาท|prasat|castle|อุทยานประวัติศาสตร์|historical park|น้ำพุร้อน|hot spring|สำนัก|หอบังคับ", re.I)
# gyms: a hall inside an army camp (ค่ายมวย = boxing camp is fine) or a float-tank spa is not a gym to walk into
NOT_GYM = re.compile(r"ค่าย(?!มวย)|military|float", re.I)
TH_MON = ["ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.", "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค."]
EN_MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
KIND = {"park": ("สวนสาธารณะ", "Park"), "track": ("ลู่วิ่ง", "Running track"), "gym": ("ฟิตเนส", "Gym"),
        "sauna": ("ซาวน่า", "Sauna"), "ice_bath": ("ไอซ์บาธ", "Ice bath"), "cryotherapy": ("ไครโอเทอราพี", "Cryotherapy"),
        "contrast": ("ซาวน่าและแช่น้ำเย็น", "Sauna and cold plunge"), "recovery_studio": ("สตูดิโอฟื้นตัว", "Recovery studio")}


def e(s):
    return html.escape(str(s), quote=True)


def bi(tag, th, en, cls=""):
    c = f' class="{cls}"' if cls else ""
    if th == en:
        return f"<{tag}{c}>{e(th)}</{tag}>"
    return f'<{tag}{c} data-th="{e(th)}" data-en="{e(en)}">{e(th)}</{tag}>'


def km(lat1, lng1, lat2, lng2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(a))


def dist(k):
    if k < 1:
        v = max(50, int(round(k * 1000 / 50.0)) * 50)
        return f"{v} ม.", f"{v} m"
    return f"{k:.1f} กม.", f"{k:.1f} km"


def thai_date(iso):
    y, m, d = (int(x) for x in iso.split("-"))
    return f"{d} {TH_MON[m-1]} {y}", f"{d} {EN_MON[m-1]} {y}"


_cache = {}


def load(province):
    if province in _cache:
        return _cache[province]
    f = PLACES / f'{province.lower().replace(" ", "-")}.json'
    osm = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    rf = PLACES / "recovery.json"
    rec = json.loads(rf.read_text(encoding="utf-8")) if rf.exists() else {}
    research = [dict(r, cat="recovery") for r in (rec.get("provinces", {}).get(province) or [])]
    if osm:  # team corrections on top of the OSM file, which is never hand-edited
        of = PLACES / "overrides.json"
        ov = json.loads(of.read_text(encoding="utf-8")) if of.exists() else {}
        drop, fix = ov.get("exclude", {}), ov.get("rename", {})
        osm = dict(osm, places=[dict(p, **{k: v for k, v in fix.get(p["osm"], {}).items() if not k.startswith("_")})
                                for p in osm.get("places", []) if p["osm"] not in drop])
    _cache[province] = (osm, research, rec.get("checkedOn"))
    return _cache[province]


def usable(p):
    return p.get("name") and p["name"].strip().lower() not in GENERIC and len(p["name"].strip()) > 2


def public_park(p):
    """A park a visitor can just walk into and run in: not ruins, a temple, a paid attraction or private grounds."""
    if p.get("historic") or p.get("military") or p.get("access") in ("private", "no") or p.get("amenity") == "place_of_worship":
        return False
    names = f'{p["name"]} {p.get("nameEn") or ""}'
    if NOT_PARK.search(names):
        return False
    parky = p["name"].startswith("สวน") or "สวนสาธารณะ" in p["name"]
    # tourist sights and fee-charging grounds only count when OSM names them as a สวน (Lumphini, Suan Luang Rama IX ...)
    if (p.get("tourism") or p.get("fee") == "yes" or p.get("natural")) and not parky:
        return False
    return True


def columns(osm, research):
    places = [p for p in (osm or {}).get("places", []) if usable(p)]
    def runnable_track(p):  # leisure=track also covers motocross, karting, horse racing
        sport, n = p.get("sport", ""), (p.get("nameEn") or p["name"]).lower()
        if any(x in n for x in ("test track", "kart", "speedway", " mx", "motocross", "circuit", "สนามแข่งรถ", "ลู่วิ่งเล็ก")):
            return False
        return not sport or any(x in sport for x in ("running", "athletics", "multi", "jogging"))
    run = [p for p in places if (p["cat"] == "park" and p.get("area", 0) >= MIN_PARK_M2 and public_park(p))
           or (p["cat"] == "track" and runnable_track(p) and p.get("access") not in ("private", "no"))]
    def real_gym(p):  # fitness_centre also tags yoga / pilates / aerobics studios
        n, sport = (p.get("nameEn") or p["name"]).lower() + " " + p["name"], p.get("sport", "")
        if any(x in n for x in ("yoga", "pilates", "lates", "aerobic", "โยคะ", "พิลาทิส", "แอโรบิก", "healing", "wellness")):
            return False
        if NOT_GYM.search(n) or p.get("military") or p.get("access") in ("private", "no"):
            return False
        return not sport or not all(x in ("yoga", "pilates", "aerobics", "dance") for x in sport.split(";"))
    gym = [p for p in places if p["cat"] == "gym" and real_gym(p)]
    # OSM "saunas" in Thailand are mostly massage parlours and men's saunas, so recovery = team research only
    rec = list(research)
    return run, gym, rec


def maps_url(p):
    if p.get("url") and p.get("cat") == "recovery":
        return p["url"]
    if p.get("lat") is None:
        return None
    q = f'{p.get("nameEn") or p["name"]} {p["lat"]},{p["lng"]}'
    return "https://www.google.com/maps/search/?api=1&query=" + urllib.parse.quote(q)


def kind_of(p):
    if p["cat"] == "recovery":
        types = p.get("type") or ["recovery_studio"]
        t = next((x for x in ("ice_bath", "contrast", "cryotherapy", "recovery_studio", "sauna") if x in types), types[0])
        return KIND.get(t, KIND["recovery_studio"])
    return KIND[p["cat"]]


def row(p, extra=None):
    name_th = p.get("nameTh") or p["name"] if p["cat"] == "recovery" else p["name"]
    name_en = p["name"] if p["cat"] == "recovery" else (p.get("nameEn") or p["name"])
    k_th, k_en = kind_of(p)
    meta_th, meta_en = k_th, k_en
    if p["cat"] == "recovery" and p.get("area") and not extra:  # race pages show distance instead
        short = lambda a: a.split("(")[0].split(",")[0].strip()  # "Nana, JLK Tower, ..." -> "Nana"
        meta_th += f' ย่าน{short(p.get("areaTh") or p["area"])}'
        meta_en += f' in {short(p["area"])}'
    if extra:
        meta_th += f" {extra[0]}"
        meta_en += f", {extra[1]}"
    url = maps_url(p)
    inner = f'{bi("b", name_th, name_en)}{bi("span", meta_th, meta_en, "pm")}'
    if not url:
        return f'        <div class="prow">{inner}</div>'
    return f'        <a class="prow" href="{e(url)}" target="_blank" rel="noopener">{inner}</a>'


def block(cols, cap):
    heads = [("ที่วิ่ง", "Places to run"), ("ฟิตเนส", "Gyms"), ("ฟื้นตัว", "Recovery")]
    sub = [("สวนและลู่วิ่งสำหรับวิ่งเบาก่อนวันแข่ง", "Parks and tracks for a shake-out run"),
           ("ยิมที่เข้าเล่นได้ระหว่างเดินทาง", "Gyms to keep your routine on the road"),
           ("ไอซ์บาธและซาวน่าหลังเข้าเส้นชัย", "Ice baths and saunas after the finish")]
    out = '  <div class="places">\n'
    for (h_th, h_en), (s_th, s_en), (rows, empty) in zip(heads, sub, cols):
        body = "\n".join(rows) if rows else "        " + bi("p", empty[0], empty[1], "pnone")
        out += (f'    <div class="pcol">\n      {bi("h3", h_th, h_en)}{bi("p", s_th, s_en, "psub")}\n'
                f'      <div class="plist">\n{body}\n      </div>\n    </div>\n')
    out += "  </div>\n"
    out += f'  <p class="placecap">{bi("span", cap[0], cap[1])}</p>\n'
    return out


def caption(osm, checked):
    f_th, f_en = thai_date(osm["fetchedOn"]) if osm else ("ไม่ทราบวัน", "date unknown")
    th = f"สวน ลู่วิ่ง และฟิตเนสจาก © ผู้ร่วมพัฒนา OpenStreetMap (ดึงข้อมูล {f_th})"
    en = f"Parks, tracks and gyms from © OpenStreetMap contributors (fetched {f_en})"
    if checked:
        c_th, c_en = thai_date(checked)
        th += f" ส่วนไอซ์บาธ ซาวน่า และสตูดิโอฟื้นตัว ทีมงานรวบรวมเอง ({c_th})"
        en += f". Ice baths, saunas and recovery studios were found by our team ({c_en})"
    th += " ทั้งหมดยังไม่ได้โทรยืนยัน เช็กเวลาเปิดก่อนไป"
    en += ". None are phone-checked yet, so check opening hours before you go."
    return th, en


def city_section(province, province_th, venues):
    """Province-wide picks; `venues` = [(lat, lng)] of this province's event starts (gyms/recovery ranked near them)."""
    osm, research, checked = load(province)
    if not osm and not research:
        return ""
    run, gym, rec = columns(osm, research)
    def near(p):
        if p.get("lat") is None or not venues:
            return 999
        return min(km(p["lat"], p["lng"], a, b) for a, b in venues)
    # biggest parks first, but only around the race venues: a province can be 150 km across
    run, gym, rec = ([p for p in L if near(p) <= CITY_KM or (p.get("lat") is None and p["cat"] == "recovery")] for L in (run, gym, rec))
    run = sorted(run, key=lambda p: -p.get("area", 0))[:CITY_N]
    gym = sorted(gym, key=lambda p: (not (p.get("web") or p.get("hours") or p.get("brand")), near(p)))[:CITY_N]
    rec = sorted(rec, key=near)[:CITY_N]
    empty = (f"ยังไม่มีข้อมูลในระยะ {CITY_KM} กม. จากสนามแข่งในจังหวัดนี้", f"Nothing listed within {CITY_KM} km of this province's race venues yet")
    rec_empty = ("ทีมงานยังไม่ได้รวบรวมที่ฟื้นตัวในจังหวัดนี้", "We have not listed recovery spots in this province yet")
    cols = list(zip([[row(p) for p in L] for L in (run, gym, rec)], [empty, empty, rec_empty]))
    return (f'<div class="band tone-white"><div class="in sec" id="train">\n'
            f'  <div class="seclabel"><span class="n" data-th="ซ้อมและฟื้นตัว" data-en="Train and recover">ซ้อมและฟื้นตัว</span>'
            f'{bi("h2", f"ที่วิ่ง ฟิตเนส และที่ฟื้นตัวใน{province_th}", f"Where to run, train and recover in {province}")}</div>\n'
            f'  {bi("p", "มาถึงก่อนวันแข่ง ยังมีที่วิ่งเบา ๆ เข้ายิม และแช่น้ำแข็งหลังเข้าเส้นชัย", "Arriving early? Here is where to shake out your legs, keep up your gym routine and cool down after the finish.", "lead")}\n'
            + block(cols, caption(osm, checked)) + '</div></div>\n')


def race_section(province, lat, lng, label_th, label_en):
    """Same three lists, nearest first, within NEAR_KM of the start. Empty string if nothing is near."""
    osm, research, checked = load(province)
    run, gym, rec = columns(osm, research)
    def pick(L):
        withd = [(km(p["lat"], p["lng"], lat, lng), p) for p in L if p.get("lat") is not None]
        withd = sorted((x for x in withd if x[0] <= NEAR_KM), key=lambda x: x[0])[:NEAR_N]
        return [row(p, (f"ห่าง{label_th} {dist(k)[0]}", f"{dist(k)[1]} from the {label_en}")) for k, p in withd]
    picked = [pick(L) for L in (run, gym, rec)]
    if not any(picked):
        return ""
    empty = (f"ไม่พบในระยะ {NEAR_KM} กม. จาก{label_th}", f"None within {NEAR_KM} km of the {label_en}")
    rec_empty = ("ทีมงานยังไม่ได้รวบรวมที่ฟื้นตัวในพื้นที่นี้", "We have not listed recovery spots around here yet")
    return block(list(zip(picked, [empty, empty, rec_empty])), caption(osm, checked))
