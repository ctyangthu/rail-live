"""Build the site into dist/.

    python3 tools/build.py

dist/index.html     高鐵, 臺鐵 and the five metro systems with their light rails on one map
dist/artifact.html  index.html's body only, for hosts that add their own document skeleton
"""
import datetime, json, pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
load = lambda p: json.loads(p.read_text(encoding="utf-8"))
compact = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))
DESCRIPTION = ("台灣軌道動態系統：台灣高鐵、臺鐵全車種，加上台北捷運、新北捷運、桃園機場捷運、臺中捷運、高雄捷運與淡海、安坑、高雄環狀輕軌，"
               "在同一張地圖上依時刻表推算每一班列車的位置，並提供車站看板、轉乘查詢與時刻表。非官方展示。")


def page(body, description):
    """title, fonts and styles come before the app markup; they belong in <head>"""
    split = body.index('<div class="app">')
    return ('<!doctype html>\n<html lang="zh-Hant">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
            f'<meta name="description" content="{description}">\n'
            + body[:split] + "</head>\n<body>\n" + body[split:] + "\n</body>\n</html>\n")


regular = sorted(DATA.glob("thsr-timetable-*.json"))[-1]
reg_from = regular.stem.removeprefix("thsr-timetable-")
hsr = {"regular": {"name": f"{int(reg_from[:4])}/{int(reg_from[5:7])}/{int(reg_from[8:])} 起適用時刻表", "from": reg_from, "trains": load(regular)},
       "special": [load(p) for p in sorted(DATA.glob("thsr-special-*.json"))]}
# extra trains announced on their own (11/27 紅眼班次, the same file as thsr-live's
# data/special-2026-11-27-redeye.json) join the special period they run in, tagged, with a note
THSR_EXTRAS = [{"file": "thsr-extra-2026-11-27-redeye.json", "tag": "紅眼",
                "note": "11/27 深夜紅眼班次，標準車廂對號座全面 77 折",
                "addedStops": ["1577", "1579"], "addedStopsNote": "本班次 11/27 新增停靠站",
                "url": "https://www.thsrc.com.tw/ArticleContent/25425adb-288e-4a11-95ea-71e45184c4be"},
               {"file": "thsr-extra-2026-12-26-extra.json", "tag": "增班",
                "note": "12/26 增開 1563、12/27 增開 1575（南港—台中），時刻與高鐵官網時刻查詢一致",
                "addedStops": [], "addedStopsNote": "",
                "url": "https://www.thsrc.com.tw/ArticleContent/f340f7b9-9560-4004-a2ca-07f5122d1c40"}]
for ex in THSR_EXTRAS:
    for t in load(DATA / ex["file"])["trains"]:
        sp = next(s for s in hsr["special"] if all(s["from"] <= d <= s["to"] for d in t["dates"]))
        note = ex["note"] + ("；" + ex["addedStopsNote"] if t["no"] in ex["addedStops"] else "")
        sp["trains"].append({**t, "tag": ex["tag"], "note": f'{note}（<a href="{ex["url"]}" target="_blank" rel="noopener">高鐵公告</a>）'})
for s in hsr["special"]:
    for d in {d for t in s["trains"] for d in (t["dates"] or [s["from"]])}:
        nos = [t["no"] for t in s["trains"] if t["dates"] is None or d in t["dates"]]
        assert len(nos) == len(set(nos)), f"duplicate 高鐵 train numbers on {d}"
# extra trains on top of the weekly timetable, each on its own dates (2026 年底週末增班); the file is
# made from thsr-live's data by transit-watch/tools/thsr_added_export.py, notes and replacements included
hsr["added"] = [load(p) for p in sorted(DATA.glob("thsr-added-*.json"))]
for a in hsr["added"]:
    for d in sorted({d for t in a["trains"] for d in t["dates"]}):
        assert not any(s["from"] <= d <= s["to"] for s in hsr["special"]), f'{a["name"]}: {d} falls in a 疏運 period'
        wd = datetime.date.fromisoformat(d).weekday()
        nos = [t["no"] for t in a["trains"] if d in t["dates"]] + [t["no"] for t in hsr["regular"]["trains"] if t["days"][wd]]
        assert len(nos) == len(set(nos)), f"duplicate 高鐵 train numbers on {d}"
# official arrival times (高鐵官網時刻查詢), as thsr-live shows them: "a" (usual days) and "ab" (the
# weekdays or dates whose arrivals differ) beside each train's "t"; the file is made from thsr-live's
# data/arrivals.json by transit-watch/tools/thsr_arrivals_export.py
arrivals = load(DATA / "thsr-arrivals.json")
searched = set(arrivals["dates"])
def period_days(s):
    d0, d1 = datetime.date.fromisoformat(s["from"]), datetime.date.fromisoformat(s["to"])
    return {(d0 + datetime.timedelta(k)).isoformat() for k in range((d1 - d0).days + 1)}
def with_arr(trains, table, days=None):
    n = 0
    for t in trains:
        x, run = table.get(t["no"]), t.get("dates") or days   # a period train without dates runs every day of it
        if not x or (run is not None and not searched & set(run)):
            continue   # never searched (e.g. a past date): the page estimates its arrivals
        for a in [x["base"], *x.get("by", {}).values()]:
            assert all(v is None or t["t"][i] not in (None, "─") for i, v in enumerate(a)), f"高鐵 {t['no']}: arrival at a station it does not stop at"
        t["a"] = x["base"]
        if "by" in x:
            t["ab"] = x["by"]
        n += 1
    return n
n_arr = with_arr(hsr["regular"]["trains"], arrivals["regular"])
for s in hsr["special"]:
    n_arr += with_arr(s["trains"], arrivals["special"].get(s["from"], {}), period_days(s))
for a in hsr["added"]:
    n_arr += with_arr(a["trains"], arrivals["added"].get(a["from"], {}))
tra = load(DATA / "tra-trains.json")
metro = load(DATA / "metro.json")
body = (ROOT / "src" / "app.html").read_text(encoding="utf-8")
for mark, value in {"__HSR_JSON__": hsr, "__TRA_JSON__": tra, "__MAP_JSON__": load(DATA / "map.json"), "__METRO_JSON__": metro}.items():
    assert mark in body, mark
    body = body.replace(mark, compact(value))

dist = ROOT / "dist"
dist.mkdir(exist_ok=True)
(dist / "index.html").write_text(page(body, DESCRIPTION), encoding="utf-8")
(dist / "artifact.html").write_text(body, encoding="utf-8")
print(f"dist/index.html {len(body.encode('utf-8')) / 1024:.0f} KB · 捷運 {len(metro['lines'])} lines, {len(metro['stations'])} stations, {len(metro['trips'])} runs · "
      f"高鐵 {len(hsr['regular']['trains'])} + 增班 {sum(len(a['trains']) for a in hsr['added'])}（到站時刻 {n_arr} 班）· 臺鐵 {len(tra['trains'])} schedules {tra['dates'][0]}–{tra['dates'][1]}")
