"""Roll finished events over to their next edition at build time.

An event is finished once the day after its last race day has come. Then:
- if it carries a `next` block, that block's keys replace the event's own
  (its `detail` is merged key by key) and the event shows the next edition;
- otherwise it switches to "next date not announced": dateTba, dateLabel TBA,
  start times cleared (they are re-announced every year) and a "last held"
  note on the blurbs.

events.json itself is never rewritten; the build only renders the rolled copy.
A daily GitHub Actions run (.github/workflows/daily-build.yml) rebuilds the
site so the switch happens on its own the day after the race.
"""
import copy
import re
from datetime import date

MON = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
TH_MON = ["ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.", "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค."]
EN_MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def last_day(ev):
    """Last race day: `endDate` if set, else the end of a ranged dateLabel ('27 NOV – 6 DEC 2026', '12–13 DEC 2026'), else `date`."""
    if ev.get("endDate"):
        return date.fromisoformat(ev["endDate"])
    m = re.search(r"(\d{1,2})(?: ([A-Z]{3}))? ?– ?(\d{1,2}) ([A-Z]{3}) (\d{4})$", ev.get("dateLabel", ""))
    if m:
        return date(int(m.group(5)), MON.index(m.group(4)) + 1, int(m.group(3)))
    return date.fromisoformat(ev["date"])


def _held(label):
    """'12–13 DEC 2026' -> ('12–13 ธ.ค. 2026', '12–13 Dec 2026')"""
    th, en = label, label
    for i, m in enumerate(MON):
        th = th.replace(m, TH_MON[i])
        en = en.replace(m, EN_MON[i])
    return th, en


def roll(ev, today=None):
    today = today or date.today()
    if ev.get("dateTba") or last_day(ev) >= today:
        return ev
    out = copy.deepcopy(ev)
    nxt = out.pop("next", None)
    out.pop("endDate", None)
    if nxt:
        detail = nxt.pop("detail", None)
        out.update(nxt)
        if detail:
            out["detail"].update(detail)
        if out.get("dateTba"):  # next edition known to exist but not dated yet
            out["dateLabel"] = "TBA"
            if "detail" in out:
                out["detail"]["dayLabel"] = "TBA"
                if not (detail and "distances" in detail):
                    for x in out["detail"].get("distances", []):
                        x["time"] = None
        return roll(out, today)
    held_th, held_en = _held(ev["dateLabel"])
    out.update(dateTba=True, dateLabel="TBA",
               blurbTh=f'{ev["blurbTh"]} รอบหน้ายังไม่ประกาศวัน (ล่าสุดจัด {held_th})',
               blurbEn=f'{ev["blurbEn"].rstrip(".")}. The next edition has no date yet (last held {held_en}).')
    if "detail" in out:
        out["detail"]["dayLabel"] = "TBA"
        for x in out["detail"].get("distances", []):
            x["time"] = None
    return out


def roll_all(events, today=None):
    return [roll(e, today) for e in events]
