"""Compare the old and new copy of a TxDOT list and record the changes by Agency Watch region.

Usage:
  python scripts/txdot_changes.py <list> <old.csv or -> <new.csv> [--checked YYYY-MM-DD]
  <list> is projected-contracts, stip or stip-revision.

Writes data/txdot/txdot-changes.json, which the Agency Watch landing page reads. The file keeps
the latest comparison for each list. A run with no change only updates that list's "checked" date.
"""
import csv, json, os, re, sys
from datetime import datetime, timezone, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from txdot_regions import region_for, region_name, MAP

OUT = "data/txdot/txdot-changes.json"
ORDER = ["north-texas", "houston", "austin", "san-antonio", "west-texas", "east-texas", "texas-statewide"]
LISTS = {
    "projected-contracts": {"name": "TxDOT Projected Contracts List",
                            "page": "https://www.txdot.gov/business/peps.html"},
    "stip": {"name": "TxDOT STIP (2027-2030 highway projects)",
             "page": "https://www.txdot.gov/projects/planning/stip/stip-2027-2030.html"},
    "utp": {"name": "TxDOT UTP (10-year plan, listed projects)",
            "page": "https://www.txdot.gov/projects/planning/utp/utp-document-library.html"},
    "stip-revision": {"name": "TxDOT STIP current revision",
                      "page": "https://www.txdot.gov/projects/planning/stip/stip-2027-2030.html"},
}
OVERSIGHT = re.compile(r"\b(CEI|OVTI|GEC|CM|PM)\b|Construction Engineering|Construction Manage|Program Manage|"
                       r"Owner Verification|General Engineering Consult|Inspection", re.I)
LARGE = 50_000_000


def today_ct():
    return (datetime.now(timezone.utc) - timedelta(hours=6)).strftime("%Y-%m-%d")


def num(s):
    try:
        return float(re.sub(r"[^\d.\-]", "", s or "") or 0)
    except ValueError:
        return 0.0


# ---------- projected contracts ----------

def read_pcl(path):
    if not path or path == "-" or not os.path.exists(path):
        return None, {}
    rows = list(csv.reader(open(path, encoding="utf-8")))
    date = ""
    for r in rows[:8]:
        if r and re.match(r"\d{4}-\d{2}-\d{2}", r[0]):
            date = r[0][:10]
    hi = next(i for i, r in enumerate(rows) if r and r[0].startswith("Estimated Date of Advertisement"))
    h = rows[hi]
    items = {}
    for r in rows[hi + 1:]:
        if len(r) < len(h) or not r[0].strip():
            continue
        d = dict(zip(h, r))
        disc = d["Discipline of Procurement"]
        dist = d["District or Division Managing Contract"]
        desc = d["Description of Procurement (Location, project limits, type of work, unique services, etc.)"]
        loc = d["Project Location (County, District, Statewide)"]
        key = re.sub(r"\W+", " ", f"{disc}|{dist}|{desc}".lower()).strip()
        wave = d["Estimated Date of Advertisement"]
        m = re.search(r"Wave (\d+)", wave)
        reg, dname = region_for(dist, loc, desc)
        short = re.search(r"\(([^)]+)\)", disc)
        val = d["Estimated Maximum Contract Value"]
        items[key] = {
            "region": reg, "district": dname or re.sub(r"\s*\(.*\)", "", dist),
            "discipline": short.group(1) if short else disc, "discipline_full": disc,
            "title": desc.rstrip("."), "location": loc, "wave": wave, "wave_n": int(m.group(1)) if m else 99,
            "type": d["Contract Type Specific Deliverable (SD) Indefinite Deliverable (ID)"],
            "contracts": d["Number of Contracts"],
            "max_value": "" if val in ("TBD", "") else f"${num(val):,.0f}",
            "oversight": bool(OVERSIGHT.search(disc)),
        }
    return date, items


def diff_pcl(old, new):
    out = []
    for k, n in new.items():
        o = old.get(k)
        if o is None:
            out.append(dict(n, change="added"))
        elif n["wave_n"] != o["wave_n"]:
            out.append(dict(n, change="moved up" if n["wave_n"] < o["wave_n"] else "moved back", was=o["wave"]))
        elif (n["max_value"], n["contracts"]) != (o["max_value"], o["contracts"]):
            out.append(dict(n, change="changed",
                            was=f'{o["contracts"]} contract(s), {o["max_value"] or "TBD"}'))
    for k, o in old.items():
        if k not in new:
            out.append(dict(o, change="dropped"))
    for x in out:
        x["rank"] = (0 if x["oversight"] else 1, x["wave_n"], x["title"])
    return out


# ---------- STIP ----------

def read_stip(path):
    if not path or path == "-" or not os.path.exists(path):
        return None, {}
    lines = open(path, encoding="utf-8").read().splitlines()
    label = ""
    for l in lines[:2]:
        if l.startswith("revision,"):
            label = l.split(",", 1)[1].strip().strip('"')
    items, seen = {}, {}
    for d in csv.DictReader(lines[2:]):
        csj = d["CSJ"].strip()
        base = csj if csj and csj != "0000-00-000" else f'MPO {d["MPO Project Number"]} {d["District"]}'
        seen[base] = seen.get(base, 0) + 1
        key = base if seen[base] == 1 else f"{base} #{seen[base]}"
        cost = num(d["YOE Cost"]) or num(d["Total Project Cost"])
        items[key] = {
            "region": d["Region"], "district": d["District"], "county": d["County"], "csj": csj if csj != "0000-00-000" else "",
            "mpo_project": d["MPO Project Number"], "highway": d["Highway"],
            "limits": " to ".join(x for x in (d["Limits From"], d["Limits To"]) if x),
            "title": d["Description"], "phase": d["Phase"], "fy": d["TIP FY"], "status": d["Status"],
            "revision": d["Revision"], "sponsor": d["Project Sponsor"], "cost_n": cost,
            "cost": f"${cost:,.0f}" if cost else "",
            "large": cost >= LARGE and "C" in d["Phase"].replace(" ", "").split(","),
        }
    return label, items


def diff_stip(old, new):
    out = []
    for k, n in new.items():
        o = old.get(k)
        if o is None:
            out.append(dict(n, change="added"))
            continue
        try:
            fy_n, fy_o = int(n["fy"]), int(o["fy"])
        except ValueError:
            fy_n = fy_o = 0
        if fy_n != fy_o and fy_n and fy_o:
            out.append(dict(n, change="moved up" if fy_n < fy_o else "moved back", was=f'FY {o["fy"]}'))
        elif o["cost_n"] and abs(n["cost_n"] - o["cost_n"]) >= max(1_000_000, 0.1 * o["cost_n"]):
            out.append(dict(n, change="cost changed", was=o["cost"]))
        elif n["status"] != o["status"]:
            out.append(dict(n, change="status changed", was=o["status"]))
    for k, o in old.items():
        if k not in new:
            out.append(dict(o, change="dropped"))
    for x in out:
        x["rank"] = (0 if x["large"] else 1, -x["cost_n"], x["title"])
    return out


# ---------- UTP ----------

def read_utp(path):
    if not path or path == "-" or not os.path.exists(path):
        return None, {}
    lines = open(path, encoding="utf-8").read().splitlines()
    label = ""
    for l in lines[:2]:
        if l.startswith("revision,"):
            label = l.split(",", 1)[1].strip().strip('"')
    items = {}
    for d in csv.DictReader(lines[2:]):
        csj = d.get("Project ID (CSJ)", "").strip()
        if not csj:
            continue
        cost = num(d.get("Est. Construction Cost", ""))
        let = d.get("Est. Let Date Range", "")
        m = re.search(r"(\d{4})", let)
        cats = [c.replace("Authorized Funding ", "") for c in d if c.startswith("Authorized Funding") and num(d[c])]
        items[csj] = {
            "region": d["Region"], "district": d["District Name"], "county": d.get("County", ""), "csj": csj,
            "highway": d.get("Highway", ""),
            "limits": " to ".join(x for x in (d.get("Limits From", ""), d.get("Limits To", "")) if x),
            "title": " to ".join(x for x in (d.get("Limits From", ""), d.get("Limits To", "")) if x),
            "fy": let.replace("FY ", ""), "let_n": int(m.group(1)) if m else 0, "action": d.get("UTP Action", ""),
            "phase": "", "cost_n": cost, "cost": f"${cost:,.0f}" if cost else "", "categories": ", ".join(cats),
            "large": cost >= LARGE,
        }
    return label, items


def diff_utp(old, new):
    out = []
    for k, n in new.items():
        o = old.get(k)
        if o is None:
            out.append(dict(n, change="added"))
        elif n["let_n"] and o["let_n"] and n["let_n"] != o["let_n"]:
            out.append(dict(n, change="moved up" if n["let_n"] < o["let_n"] else "moved back", was=f'FY {o["fy"]}'))
        elif o["cost_n"] and abs(n["cost_n"] - o["cost_n"]) >= max(1_000_000, 0.1 * o["cost_n"]):
            out.append(dict(n, change="cost changed", was=o["cost"]))
    for k, o in old.items():
        if k not in new:
            out.append(dict(o, change="dropped"))
    for x in out:
        x["rank"] = (0 if x["large"] else 1, -x["cost_n"], x["csj"])
    return out


# ---------- output ----------

def group(changes):
    groups = []
    for reg in ORDER:
        items = sorted((c for c in changes if c["region"] == reg), key=lambda c: c["rank"])
        for c in items:
            c.pop("rank", None)
            c.pop("cost_n", None)
            c.pop("wave_n", None)
            c.pop("let_n", None)
        if items:
            groups.append({"region": reg, "region_name": region_name(reg), "items": items})
    return groups


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    checked = today_ct()
    if "--checked" in sys.argv:
        checked = sys.argv[sys.argv.index("--checked") + 1]
        args.remove(checked)
    lid, old_path, new_path = args[:3]
    data = json.load(open(OUT)) if os.path.exists(OUT) else {"about": "Latest change for each TxDOT list, by Agency Watch region.", "lists": {}}
    prev = data["lists"].get(lid, {})
    if lid == "projected-contracts":
        odate, old = read_pcl(old_path)
        ndate, new = read_pcl(new_path)
        changes = diff_pcl(old, new) if odate is not None else []
        count = len(new)
    elif lid == "utp":
        odate, old = read_utp(old_path)
        ndate, new = read_utp(new_path)
        changes = diff_utp(old, new) if odate is not None else []
        count = len(new)
    else:
        odate, old = read_stip(old_path)
        ndate, new = read_stip(new_path)
        changes = diff_stip(old, new) if odate is not None else []
        count = len(new)
    same_list = odate is not None and not changes and prev
    if same_list:
        prev["checked"] = checked
        data["lists"][lid] = prev
    else:
        summary = {}
        for c in changes:
            summary[c["change"]] = summary.get(c["change"], 0) + 1
        data["lists"][lid] = dict(LISTS[lid], **{
            "list_date": ndate, "previous_date": odate if odate is not None else None,
            "baseline": odate is None, "compared_on": checked, "checked": checked,
            "entries": count, "summary": summary, "groups": group(changes)})
    # What is on the list now for Texas statewide items (divisions and statewide programs).
    sw = [dict(x) for x in new.values() if x["region"] == "texas-statewide"]
    if lid == "projected-contracts":
        sw.sort(key=lambda x: (0 if x["oversight"] else 1, x["wave_n"], x["title"]))
    else:
        sw.sort(key=lambda x: -x["cost_n"])
    for x in sw:
        x.pop("cost_n", None); x.pop("wave_n", None); x.pop("let_n", None)
    data["lists"][lid]["statewide_now"] = sw[:12]
    data["lists"][lid]["statewide_count"] = len(sw)
    if lid in ("stip-revision", "utp"):
        # What the list holds now: the largest projects in each region
        # (for the UTP, the largest new authorizations).
        hl = sorted((x for x in new.values() if lid != "utp" or x["action"] == "New Authorization"),
                    key=lambda x: -x["cost_n"])
        data["lists"][lid]["highlights"] = [
            {"region": reg, "region_name": region_name(reg),
             "items": [{k: v for k, v in x.items() if k not in ("cost_n", "let_n")} for x in hl if x["region"] == reg][:5]}
            for reg in ORDER if any(x["region"] == reg for x in hl)]
    data["updated"] = checked
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(data, open(OUT, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    l = data["lists"][lid]
    print(lid, "baseline" if l["baseline"] else l["summary"], "entries", l["entries"])


if __name__ == "__main__":
    main()
