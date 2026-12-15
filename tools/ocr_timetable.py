"""Read 新北捷運's 環狀線 station timetables, which are PDFs of images, with macOS's own text recognition.

    python3 tools/ocr_timetable.py            every raw/official/ntmc/Y*.pdf → Y*.tables.json

Needs macOS (Vision, PDFKit) and the Swift compiler of the Command Line Tools; tools/ocr_pdf.swift is
built into raw/official/.bin/ on first use. Results are kept: delete a .tables.json to read it again.

A PDF holds four tables (platform 1 and 2, weekdays and weekends) or, at a terminus, two of full
height; every table has the rows 06 … 23 and 00. Each reading of the page misses a few numbers and
hardly ever invents one, so a row is the union of seven readings: the row cropped alone at three
sizes, the whole page and its quarter at two. Numbers that two readings place at the same spot count
once. The union still had four errors on 2026-12-15 (three invented numbers and an official "9" printed
for 09); official.OCR_FIXES corrects them after a check against the images.
"""
import collections, json, os, pathlib, re, subprocess, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC = ROOT / "tools" / "ocr_pdf.swift"
BIN = ROOT / "raw" / "official" / ".bin" / "ocr_pdf"
ROWS = list(range(6, 24)) + [24]


def binary():
    if not BIN.exists() or BIN.stat().st_mtime < SRC.stat().st_mtime:
        BIN.parent.mkdir(parents=True, exist_ok=True)
        cache = BIN.parent / "module-cache"
        subprocess.run(["swiftc", "-O", str(SRC), "-o", str(BIN), "-module-cache-path", str(cache)], check=True)
    return str(BIN)


def run(pdf, scale, rects=None):
    args = [binary(), str(pdf)] + ([rects] if rects else [])
    return subprocess.run(args, capture_output=True, text=True, check=True, env={**os.environ, "OCR_SCALE": scale}).stdout


def boxes(text):
    for line in text.splitlines():
        head, t = line.split("\t", 1)
        _, k, x, y, w, h = head.split()
        yield k, float(x), float(y), float(w), float(h), t.strip()


def numbers(t):
    """'35 42 4650' → [35, 42, 46, 50]; anything else is not a list of minutes"""
    if not re.fullmatch(r"[\d ]+", t): return None
    out = []
    for part in t.split():
        if len(part) % 2: return None          # the tables print two digits; an odd run is a misread
        out += [int(part[j:j + 2]) for j in range(0, len(part), 2)]
    return out


def tables(pdf):
    """{table: {hour: [minutes]}}, tables 0 … 3 = platform 1 weekdays, platform 1 weekends,
    platform 2 weekdays, platform 2 weekends (a terminus has only 0 and 1)"""
    firsts = {sc: run(pdf, sc) for sc in ("6", "4")}
    tops = [y + h / 2 for k, x, y, w, h, t in boxes(firsts["6"]) if k == "0" and numbers(t) and 0.15 < y < 0.93]
    # the two templates' rows sit at fixed heights (fractions of the page, from the top)
    four = any(y < 0.27 for y in tops) and any(y > 0.6 for y in tops)
    rows_at = {0: (0.2315, 0.5025), 1: (0.2315, 0.5025), 2: (0.6235, 0.8940), 3: (0.6235, 0.8940)} if four else \
              {0: (0.3065, 0.8770), 1: (0.3065, 0.8770)}
    geo = {q: ((0.100, 0.485) if q % 2 == 0 else (0.578, 0.975)) + ys for q, ys in rows_at.items()}
    rects = []
    for q, (x0, x1, y0, y1) in geo.items():
        step = (y1 - y0) / (len(ROWS) - 1)
        rects += [f"{q}-{r} 0 {x0 - 0.01:.4f} {y0 + r * step - step * 0.6:.4f} {x1 - x0 + 0.02:.4f} {step * 1.2:.4f}" for r in range(len(ROWS))]
    path = pathlib.Path(str(pdf) + ".rows"); path.write_text("\n".join(rects))
    seconds = {sc: run(pdf, sc, str(path)) for sc in ("6", "4", "9")}
    path.unlink()

    reads = collections.defaultdict(lambda: collections.defaultdict(list))     # (table, row) → reading → [(x, minute)]
    def add(src, q, r, x, w, n):
        for j, m in enumerate(n): reads[(q, r)][src].append((x + w * (j + 0.5) / len(n), m))
    for sc, text in seconds.items():
        for tag, x, y, w, h, t in boxes(text):
            q, r = map(int, tag.split("-")); n = numbers(t)
            if n: add("row" + sc, q, r, x, w, n)
    for sc, text in firsts.items():
        for k, x, y, w, h, t in boxes(text):
            n = numbers(t)
            if not n: continue
            for q, (x0, x1, y0, y1) in geo.items():
                if not (x0 - 0.005 <= x <= x1 and y0 - 0.03 < y + h / 2 < y1 + 0.03): continue
                if k != "0" and (not four or k != str(q + 1)): continue      # a quarter is one table of a four-table page
                step = (y1 - y0) / (len(ROWS) - 1); r = round((y + h / 2 - y0) / step)
                if 0 <= r < len(ROWS) and abs(y + h / 2 - (y0 + r * step)) < step * 0.3:
                    add(("page" if k == "0" else "quarter") + sc, q, r, x, w, n)

    ok = lambda v: v == sorted(set(v)) and all(m <= 59 for m in v)
    out, doubt = collections.defaultdict(dict), []
    for (q, r), src in sorted(reads.items()):
        good = {k: v for k, v in src.items() if ok([m for _, m in sorted(v)])} or src     # leave out misordered readings
        merged = []
        for x, m in sorted(p for v in good.values() for p in v):
            if not any(abs(x - x2) < 0.02 and m == m2 for x2, m2 in merged): merged.append((x, m))
        mins = [m for _, m in sorted(merged)]
        if not ok(mins):
            doubt.append([q, ROWS[r], mins]); mins = sorted({m for m in mins if m <= 59})
        out[q][ROWS[r]] = mins
    return {"tables": {str(q): {str(h): v for h, v in t.items()} for q, t in sorted(out.items())}, "doubtful_rows": doubt}


def main():
    for pdf in sorted((ROOT / "raw" / "official" / "ntmc").glob("Y*.pdf")):
        dest = pdf.with_suffix(".tables.json")
        if dest.exists(): continue
        res = tables(pdf)
        dest.write_text(json.dumps(res, ensure_ascii=False))
        print(f"  {dest.relative_to(ROOT)}: " + ", ".join(f"{q}: {sum(map(len, t.values()))}" for q, t in res["tables"].items())
              + (f"  doubtful rows {res['doubtful_rows']}" if res["doubtful_rows"] else ""), flush=True)


if __name__ == "__main__":
    main()
