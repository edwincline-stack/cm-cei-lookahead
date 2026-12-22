"""Download TxDOT's STIP highway project lists and save them as CSV files.

TxDOT publishes STIP project data only as Tableau views (no Excel or CSV link):
  - the full 2027-2030 STIP highway table (TxDOT says it is updated daily), and
  - the table for the current quarterly revision (for example the November 2026 revision).
This script downloads both views' CSV exports, folds the funding rows into one row per
project, adds a Region column, and writes:
  data/txdot/stip.csv            full STIP, one row per project
  data/txdot/stip-revision.csv   projects in the current revision
  data/txdot/stip-meta.json      sources, revision name, row counts
It runs in GitHub Actions because txdot.gov is not reachable from the chat's environment.
"""
import csv, io, json, os, re, sys, time, http.cookiejar, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from txdot_regions import region_for

PAGES = [
    "https://www.txdot.gov/projects/planning/stip/stip-2027-2030.html",
    "https://www.txdot.gov/projects/planning/stip/stip-dashboards.html",
]
FULL_VIEW = "https://tableau.txdot.gov/views/STIP2027-2030DataTable-Highway/eSTIPData"
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
UA = {"User-Agent": "Mozilla/5.0 (compatible; agency-watch/1.0)"}
OUT_COLS = ["Region", "District", "County", "City", "MPO", "CSJ", "MPO Project Number", "Highway",
            "Limits From", "Limits To", "Description", "Phase", "Categories", "TIP FY", "Revision",
            "Status", "Project Sponsor", "Total Project Cost", "YOE Cost", "Funding In List"]

jar = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def get(url, timeout=120):
    with opener.open(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.read()


def find_revision_view():
    """Return (view_url, revision_label, page_url) for the current revision's highway table."""
    for page in PAGES:
        try:
            html = get(page).decode("utf-8", "ignore")
        except Exception as e:
            print("page failed", page, e)
            continue
        links = re.findall(r'href="(https://tableau\.txdot\.gov/views/[^"?#]*DataTable-Highway[^"?#]*)', html)
        links = [u for u in links if "Rev/" in u]
        if links:
            view = sorted(set(links))[0]
            rev = re.search(r"((?:%s) \d{4}) [Rr]evision" % MONTHS, html)
            label = rev.group(1) + " revision" if rev else ""
            if not label:
                m = re.search(r"([A-Z][a-z]{2})(\d{2})Rev", view)
                label = f"{m.group(1)} 20{m.group(2)} revision" if m else ""
            return view, label, page
    return None, "", ""


def tableau_csv(view, tries=6):
    """Download a Tableau view's CSV export (guest access). TxDOT's server sometimes refuses; retry."""
    last = None
    for i in range(tries):
        try:
            try:
                get(view + "?:embed=y&:showVizHome=no")  # guest session cookie
            except Exception:
                pass
            text = get(view + ".csv", timeout=600).decode("utf-8-sig", "ignore")
            if "<html" in text[:500].lower():
                raise RuntimeError("got a web page, not CSV")
            return text
        except Exception as e:
            last = e
            print(f"try {i + 1} failed for {view}: {e}")
            time.sleep(120)
    raise RuntimeError(f"Tableau CSV export failed for {view}: {last}")


def num(s):
    try:
        return float(re.sub(r"[^\d.\-]", "", s or "") or 0)
    except ValueError:
        return 0.0


def money(x):
    return f"{x:,.0f}" if x else ""


def projects(text):
    """Fold Tableau's one-row-per-funding-source export into one row per project."""
    rows = list(csv.DictReader(io.StringIO(text)))
    out = {}
    for r in rows:
        g = lambda k: (r.get(k) or "").strip()
        if g("Revision") == "All" or g("STATUS") == "All":
            continue  # grand-total row
        key = (g("CSJ"), g("MPO PROJECT NUMBER"), g("DISTRICT"), g("HIGHWAY NUMBER"),
               g("LIMITS FROM"), g("LIMITS TO"), g("DESCRIPTION"))
        p = out.get(key)
        if p is None:
            reg, dist = region_for(g("DISTRICT"), g("COUNTY"),
                                   " ".join([g("HIGHWAY NUMBER"), g("DESCRIPTION")]))
            p = out[key] = {
                "Region": reg, "District": dist or g("DISTRICT").title(), "County": g("COUNTY").title(),
                "City": g("CITY").title(), "MPO": g("MPO").title(), "CSJ": g("CSJ"),
                "MPO Project Number": g("MPO PROJECT NUMBER"), "Highway": g("HIGHWAY NUMBER"),
                "Limits From": g("LIMITS FROM"), "Limits To": g("LIMITS TO"),
                "Description": g("DESCRIPTION"), "Phase": g("Phase"), "_cats": set(),
                "TIP FY": g("TIP FY"), "Revision": g("Revision"), "Status": g("STATUS"),
                "Project Sponsor": g("PROJECT SPONSOR"), "Total Project Cost": num(g("TOTAL PROJECT COST")),
                "YOE Cost": 0.0, "_fund": 0.0, "_yoe": set()}
        if g("CATEGORY"):
            p["_cats"].add(g("CATEGORY"))
        p["_fund"] += num(g("AMOUNT"))
        # YOE Cost repeats on each funding row of a category; count it once per category.
        if g("CATEGORY") not in p["_yoe"]:
            p["_yoe"].add(g("CATEGORY"))
            p["YOE Cost"] += num(g("YOE Cost"))
        p["Total Project Cost"] = max(p["Total Project Cost"], num(g("TOTAL PROJECT COST")))
    res = []
    for p in out.values():
        p["Categories"] = ", ".join(sorted(p.pop("_cats")))
        p["Funding In List"] = money(p.pop("_fund"))
        p.pop("_yoe")
        p["Total Project Cost"] = money(p["Total Project Cost"])
        p["YOE Cost"] = money(p["YOE Cost"])
        res.append(p)
    res.sort(key=lambda p: (p["Region"], p["District"], p["CSJ"] or "~", p["MPO Project Number"], p["Description"]))
    return res, len(rows)


def write(path, source, label, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["source", source])
        w.writerow(["revision", label])
        w.writerow(OUT_COLS)
        for p in rows:
            w.writerow([p.get(c, "") for c in OUT_COLS])


def main():
    os.makedirs("data/txdot", exist_ok=True)
    meta_path = "data/txdot/stip-meta.json"
    meta = json.load(open(meta_path)) if os.path.exists(meta_path) else {}
    meta.pop("columns", None); meta.pop("district_column", None); meta.pop("county_column", None)
    view, label, page = find_revision_view()
    print("revision view:", view, "|", label or "revision name not found")
    ok = 0
    for name, src, path in (("revision", view, "data/txdot/stip-revision.csv"),
                            ("full", FULL_VIEW, "data/txdot/stip.csv")):
        if not src:
            print("no", name, "view found")
            continue
        try:
            rows, raw = projects(tableau_csv(src))
        except Exception as e:
            print(e)
            continue
        if not rows:
            print(name, "export had no project rows; keeping the old file")
            continue
        write(path, src, label, rows)
        meta[name] = {"source": src, "revision": label, "projects": len(rows), "export_rows": raw,
                      "regions": {r: sum(1 for p in rows if p["Region"] == r) for r in sorted({p["Region"] for p in rows})}}
        ok += 1
    meta["page"] = page
    meta["current_revision"] = label
    json.dump(meta, open(meta_path, "w"), indent=1)
    print(json.dumps(meta, indent=1))
    if not ok:
        raise SystemExit("No STIP table could be downloaded this run.")


if __name__ == "__main__":
    main()
