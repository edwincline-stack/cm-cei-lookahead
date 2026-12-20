"""Sort a TxDOT item (projected contract or STIP project) into an Agency Watch region.

Rules live in data/txdot/regions.json so they can be edited without code changes.
"""
import json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
MAP = json.load(open(os.path.join(HERE, "..", "data", "txdot", "regions.json"), encoding="utf-8"))
DISTRICTS = MAP["districts"]
_NAMES = sorted(DISTRICTS, key=len, reverse=True)


def district_name(text):
    """Find a TxDOT district name, code or number in free text. Returns e.g. 'Fort Worth' or ''."""
    t = (text or "").strip()
    if not t:
        return ""
    for name in _NAMES:
        if re.search(r"\b" + re.escape(name) + r"\b", t, re.I):
            return name
    for code, name in MAP["district_codes"].items():
        if re.search(r"\b" + code + r"\b", t):
            return name
    m = re.fullmatch(r"0?(\d{1,2})", t)
    if m and m.group(1) in MAP["district_numbers"]:
        return MAP["district_numbers"][m.group(1)]
    return ""


def region_for(district="", county="", text=""):
    """Return (region_id, district_name). Statewide when no district is found."""
    d = district_name(district)
    for c, reg in MAP["county_overrides"].items():
        if county and re.search(r"\b" + re.escape(c) + r"\b", county, re.I):
            return reg, d
    if not d:
        return "texas-statewide", ""
    for o in MAP["text_overrides"]:
        if o["district"] == d and o["contains"].lower() in (text or "").lower():
            return o["region"], d
    return DISTRICTS[d], d


def region_name(region_id):
    return MAP["regions"].get(region_id, region_id)
