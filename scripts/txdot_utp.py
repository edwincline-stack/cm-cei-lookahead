"""Download TxDOT's current UTP (Unified Transportation Program) project list and save it as CSV.

TxDOT posts each year's UTP project list as an Excel file ("Listed projects") on its UTP
document library page. This script finds the newest one, reads every sheet, adds Region and
District columns, and writes:
  data/txdot/utp.csv        one row per listed project
  data/txdot/utp-meta.json  source, UTP year, row count, counts by region, other files posted
It runs in GitHub Actions because txdot.gov is not reachable from the chat's environment.
"""
import csv, io, json, os, re, sys, urllib.request
import openpyxl

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from txdot_regions import region_for

PAGE = "https://www.txdot.gov/projects/planning/utp/utp-document-library.html"
FALLBACK = "https://ftp.txdot.gov/pub/txdot/get-involved/tpp/utp/2027utp-searchable.xlsx"
UA = {"User-Agent": "Mozilla/5.0 (compatible; agency-watch/1.0)"}


def get(url, timeout=300):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def clean(c):
    if c is None:
        return ""
    if isinstance(c, float) and c.is_integer():
        c = int(c)
    return re.sub(r"\s+", " ", str(c)).strip()


def main():
    url, year, extras = FALLBACK, "", []
    try:
        html = get(PAGE).decode("utf-8", "ignore")
        links = sorted(set(re.findall(r'href="([^"]*?(\d{4})utp[^"]*searchable[^"]*\.xlsx)"', html, re.I)),
                       key=lambda x: x[1], reverse=True)
        if links:
            url, year = links[0]
        # Other files posted for that UTP year (updates, administrative changes).
        y = year or "2027"
        extras = sorted({h for h in re.findall(r'href="([^"]+)"', html)
                         if y in h and re.search(r"utp|admin", h, re.I) and "searchable" not in h})
    except Exception as e:
        print("library page failed:", e)
    if url.startswith("/"):
        url = "https://www.txdot.gov" + url
    year = year or (re.search(r"(\d{4})utp", url).group(1) if re.search(r"(\d{4})utp", url) else "")
    print("UTP list:", url, "| year", year)
    wb = openpyxl.load_workbook(io.BytesIO(get(url)), data_only=True, read_only=True)
    header, rows = None, []
    for ws in wb.worksheets:
        h, n = None, 0
        for raw in ws.iter_rows(values_only=True):
            cells = [clean(c) for c in raw]
            if not any(cells):
                continue
            if h is None:
                joined = " ".join(cells).upper()
                if "CSJ" in joined and ("DISTRICT" in joined or "COUNTY" in joined):
                    h = cells
                continue
            rows.append(dict(zip(h, cells)))
            n += 1
        if h and header is None:
            header = h
        print("sheet", ws.title, "| header:", h, "| rows", n)
    if not rows:
        raise SystemExit("UTP workbook had no project rows")
    pick = lambda *w: next((c for c in header if c and all(x in c.upper() for x in w)), None)
    dcol, ccol = pick("DISTRICT"), pick("COUNTY")
    tcols = [c for c in header if c and re.search(r"HWY|HIGHWAY|DESC|LIMIT", c.upper())]
    cols = [c for c in header if c]
    for r in rows:
        reg, d = region_for(r.get(dcol, "") if dcol else "", r.get(ccol, "") if ccol else "",
                            " ".join(r.get(c, "") for c in tcols))
        r["Region"], r["District Name"] = reg, d or (r.get(dcol, "") if dcol else "")
    kcol = pick("CSJ")
    rows.sort(key=lambda r: (r["Region"], r.get(kcol, "") if kcol else "", [r.get(c, "") for c in cols]))
    out_cols = ["Region", "District Name"] + cols
    os.makedirs("data/txdot", exist_ok=True)
    with open("data/txdot/utp.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["source", url])
        w.writerow(["revision", f"{year} UTP" if year else ""])
        w.writerow(out_cols)
        for r in rows:
            w.writerow([r.get(c, "") for c in out_cols])
    meta = {"source": url, "page": PAGE, "utp_year": year, "projects": len(rows), "columns": out_cols,
            "regions": {g: sum(1 for r in rows if r["Region"] == g) for g in sorted({r["Region"] for r in rows})},
            "other_files_for_year": extras}
    json.dump(meta, open("data/txdot/utp-meta.json", "w"), indent=1)
    print(json.dumps(meta, indent=1))


if __name__ == "__main__":
    main()
