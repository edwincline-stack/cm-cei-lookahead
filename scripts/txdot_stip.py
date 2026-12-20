"""Download TxDOT's current STIP highway project list and save it as data/txdot/stip.csv.

TxDOT publishes STIP project data only as Tableau views (no Excel or CSV link). This script
finds the current revision's "Highway projects" Tableau view on the STIP page, downloads its
CSV export, adds Region and District columns, and writes stip.csv plus stip-meta.json.
Runs in GitHub Actions because txdot.gov is not reachable from the chat's environment.
"""
import csv, io, json, os, re, sys, http.cookiejar, urllib.request, urllib.parse
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from txdot_regions import region_for

OUT = "data/txdot/stip.csv"
META = "data/txdot/stip-meta.json"
PAGES = [
    "https://www.txdot.gov/projects/planning/stip/stip-2027-2030.html",
    "https://www.txdot.gov/projects/planning/stip/stip-dashboards.html",
]
FALLBACK_VIEW = "https://tableau.txdot.gov/views/STIP2027-2030DataTable-Highway/eSTIPData"
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
UA = {"User-Agent": "Mozilla/5.0 (compatible; agency-watch/1.0)"}

jar = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def get(url, timeout=90):
    req = urllib.request.Request(url, headers=UA)
    with opener.open(req, timeout=timeout) as r:
        return r.read(), r.headers.get("Content-Type", "")


def find_view():
    """Return (view_url, revision_label, page_url)."""
    for page in PAGES:
        try:
            html = get(page)[0].decode("utf-8", "ignore")
        except Exception as e:
            print("page failed", page, e)
            continue
        links = re.findall(r'href="(https://tableau\.txdot\.gov/views/[^"?#]*DataTable-Highway[^"?#]*)', html)
        rev = re.search(r"((?:%s) \d{4}) [Rr]evision" % MONTHS, html)
        label = rev.group(1) + " revision" if rev else ""
        if links:
            # Prefer a revision-specific view (its name ends in e.g. Nov26Rev).
            links.sort(key=lambda u: ("Rev" not in u.split("/")[-2], u))
            view = links[0]
            if not label:
                m = re.search(r"([A-Z][a-z]{2})(\d{2})Rev", view)
                label = f"{m.group(1)} 20{m.group(2)} revision" if m else ""
            return view, label, page
    return FALLBACK_VIEW, "", ""


def tableau_csv(view):
    """Download a Tableau view's CSV export (guest access)."""
    base = view.split("?")[0]
    try:
        get(base + "?:embed=y&:showVizHome=no")  # sets the guest session cookie
    except Exception as e:
        print("embed page failed", e)
    last = None
    for suffix in (".csv", ".csv?:showVizHome=no"):
        try:
            data, ctype = get(base + suffix, timeout=300)
            text = data.decode("utf-8-sig", "ignore")
            if "<html" in text[:500].lower():
                last = "got HTML, not CSV"
                continue
            return text
        except Exception as e:
            last = e
    raise SystemExit(f"Tableau CSV export failed for {base}: {last}")


def pick(cols, *words):
    for c in cols:
        lc = c.lower()
        if all(w in lc for w in words):
            return c
    return None


def main():
    view, label, page = find_view()
    print("view:", view, "| revision:", label or "unknown")
    text = tableau_csv(view)
    rows = list(csv.DictReader(io.StringIO(text)))
    if not rows:
        raise SystemExit("Tableau CSV had no rows")
    cols = list(rows[0].keys())
    print("columns:", cols, "rows:", len(rows))

    # Long format (Measure Names / Measure Values): pivot back to one row per project.
    if "Measure Names" in cols and "Measure Values" in cols:
        keys = [c for c in cols if c not in ("Measure Names", "Measure Values")]
        wide = {}
        for r in rows:
            k = tuple(r[c] for c in keys)
            wide.setdefault(k, dict(zip(keys, k)))[r["Measure Names"]] = r["Measure Values"]
        rows = list(wide.values())
        cols = keys + sorted({c for r in rows for c in r} - set(keys))

    dcol = pick(cols, "district") or pick(cols, "dist")
    ccol = pick(cols, "county") or pick(cols, "cnty")
    tcols = [c for c in cols if any(w in c.lower() for w in ("hwy", "highway", "limit", "descr", "project"))]
    out_cols = ["Region", "District"] + [c for c in cols if c not in ("Region", "District")]
    for r in rows:
        txt = " ".join(r.get(c, "") for c in tcols)
        reg, dist = region_for(r.get(dcol, "") if dcol else "", r.get(ccol, "") if ccol else "", txt)
        r["Region"], r["District"] = reg, dist or r.get(dcol, "")

    # Stable order, so a re-sorted export doesn't look like a change.
    kcol = pick(cols, "csj") or pick(cols, "control")
    rows.sort(key=lambda r: ((r.get(kcol, "") if kcol else ""), [r.get(c, "") for c in cols]))
    os.makedirs("data/txdot", exist_ok=True)
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["source", view.split("?")[0]])
        w.writerow(["revision", label])
        w.writerow(out_cols)
        for r in rows:
            w.writerow([r.get(c, "") for c in out_cols])
    meta = {"source": view.split("?")[0], "page": page, "revision": label, "rows": len(rows),
            "columns": out_cols, "district_column": dcol, "county_column": ccol}
    # Keep the fetch time out of the meta file so an unchanged list makes no commit.
    json.dump(meta, open(META, "w"), indent=1)
    print(json.dumps(meta, indent=1))


if __name__ == "__main__":
    main()
