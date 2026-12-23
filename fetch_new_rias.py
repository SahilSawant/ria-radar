#!/usr/bin/env python3
"""New RIA Radar, steps 1-2 (+ people): SEC/state/representative feeds -> 01_raw.csv, 02_candidates.csv.

    python fetch_new_rias.py --contact you@yourcompany.com --days 30

Standard library only. Feeds are kept in data/raw; a feed is downloaded again only when the SEC has a newer file.
"""
import argparse
import csv
import gzip
import io
import json
import os
import re
import statistics
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = "https://reports.adviserinfo.sec.gov/reports/CompilationReports"
MANIFEST = BASE + "/CompilationReports.manifest.json"

# Large broker-dealers / wirehouses. A move from one of these is the "breakaway" signal.
LARGE_BD = [
    "WELLS FARGO", "MERRILL", "MORGAN STANLEY", "UBS ", "J.P. MORGAN", "JPMORGAN", "J P MORGAN",
    "GOLDMAN", "EDWARD JONES", "EDWARD D. JONES", "RAYMOND JAMES", "AMERIPRISE", "STIFEL", "RBC CAPITAL",
    "RBC WEALTH", "CITIGROUP", "BANK OF AMERICA", "NORTHWESTERN MUTUAL", "CHARLES SCHWAB", "FIDELITY BROKERAGE",
    "VANGUARD", "BAIRD", "TRUIST", "JANNEY", "OPPENHEIMER", "PNC INVESTMENTS", "US BANCORP", "U.S. BANCORP",
    # Large independent broker-dealers: a common starting point for advisors going fully independent.
    # Osaic was Advisor Group; its older firm names still show up in past registrations.
    "LPL FINANCIAL", "OSAIC", "ROYAL ALLIANCE", "SAGEPOINT", "FSC SECURITIES", "WOODBURY FINANCIAL",
    "SECURITIES AMERICA", "CETERA", "COMMONWEALTH EQUITY SERVICES", "COMMONWEALTH FINANCIAL NETWORK",
    "CAMBRIDGE INVESTMENT RESEARCH", "KESTRA INVESTMENT SERVICES",
    # Insurance-owned broker-dealers.
    "EQUITABLE ADVISORS", "AXA ADVISORS", "MML INVESTORS SERVICES", "LINCOLN FINANCIAL", "PRUCO SECURITIES",
    "NYLIFE SECURITIES", "PARK AVENUE SECURITIES",
]

RAW_FIELDS = [
    "crd", "name", "legal_name", "regulator", "reg_date", "reg_status", "employees", "adv_staff", "aum",
    "plans", "manages_individuals", "phone", "city", "state", "website", "linkedin_url", "socials", "maybe_not_new",
]
PEOPLE_FIELDS = ["founder_name", "founder_designations", "people", "prior_firm", "prior_firm_end", "breakaway"]


# Social profiles a firm lists among its Form ADV web addresses (Schedule D 1.I), matched on the host.
SOCIAL_HOSTS = [
    ("LinkedIn", ("linkedin.com",)), ("Facebook", ("facebook.com", "fb.com", "fb.me")), ("X", ("x.com", "twitter.com")),
    ("Instagram", ("instagram.com",)), ("YouTube", ("youtube.com", "youtu.be")), ("TikTok", ("tiktok.com",)),
    ("Threads", ("threads.net", "threads.com")), ("Bluesky", ("bsky.app",)), ("Pinterest", ("pinterest.com",)),
    ("Reddit", ("reddit.com",)), ("Medium", ("medium.com",)), ("Substack", ("substack.com",)), ("Vimeo", ("vimeo.com",)),
    ("Spotify", ("spotify.com",)), ("Apple Podcasts", ("podcasts.apple.com",)),
]


# ----------------------------------------------------------------------------- download
def user_agent(contact):
    return "pravar-new-ria-radar (%s)" % contact if contact else "pravar-new-ria-radar"


def http_get(url, dest, contact):
    req = urllib.request.Request(url, headers={"User-Agent": user_agent(contact)})
    with urllib.request.urlopen(req, timeout=120) as r, open(dest + ".part", "wb") as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
    os.replace(dest + ".part", dest)


FEEDS = (("sec", "IA_FIRM_SEC_Feed"), ("state", "IA_FIRM_STATE_Feed"), ("indvl", "IA_INDVL_Feed"))


def name_date(fn):
    """Feed names end in _MM_DD_YYYY, so plain string order breaks at the new year."""
    m = re.search(r"_(\d\d)_(\d\d)_(\d{4})\.", fn)
    return (m.group(3), m.group(1), m.group(2), fn) if m else ("", "", "", fn)


def newest(names):
    """feed key -> newest file name among `names`."""
    found = {}
    for fn in names:
        for key, tag in FEEDS:
            if fn.startswith(tag) and not fn.endswith(".part"):
                if key not in found or name_date(fn) > name_date(found[key]):
                    found[key] = fn
    return found


def ensure_files(raw_dir, contact):
    """Return dict sec/state/indvl -> local path, downloading any feed the manifest has a newer file for.
    If the manifest can't be reached, the newest local files are used."""
    os.makedirs(raw_dir, exist_ok=True)
    local = newest(os.listdir(raw_dir))
    try:
        req = urllib.request.Request(MANIFEST, headers={"User-Agent": user_agent(contact)})
        files = json.load(urllib.request.urlopen(req, timeout=60))["files"]
    except Exception as e:
        if len(local) < len(FEEDS):
            raise
        print("warning: SEC manifest unreachable (%s); using local files %s" % (e, ", ".join(sorted(local.values()))),
              file=sys.stderr)
        files = []
    sizes = {f["name"]: f.get("size") for f in files}
    for key, name in newest(sizes).items():
        if key not in local or name_date(name) > name_date(local[key]):
            print("downloading %s (%s)" % (name, sizes[name]), file=sys.stderr)
            http_get(BASE + "/" + name, os.path.join(raw_dir, name), contact)
            local[key] = name
    return {k: os.path.join(raw_dir, v) for k, v in local.items()}


# ----------------------------------------------------------------------------- parsing
def pdate(s):
    try:
        return datetime.strptime(s[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def to_int(s):
    try:
        return int(float(s))
    except (TypeError, ValueError):
        return None


def open_xml(path):
    if path.endswith(".gz"):
        return gzip.open(path, "rb")
    return open(path, "rb")


def split_url(url):
    try:
        return urllib.parse.urlsplit(url if "//" in url else "//" + url)
    except ValueError:
        return urllib.parse.urlsplit("")


def url_host(url):
    host = split_url(url).hostname or ""
    return host[4:] if host.startswith("www.") else host


def social_platform(url):
    """Platform label for a social profile URL, else ''. Matches the host, so box.com is not x.com."""
    host = url_host(url)
    return next((label for label, ds in SOCIAL_HOSTS if any(host == d or host.endswith("." + d) for d in ds)), "")


def socials_field(sites):
    """'Label: url; Label: url' for every social profile the firm filed, in filed order, duplicates dropped.
    Some firms pack several addresses into one entry, so each entry is split on spaces, commas and semicolons.
    A bare platform home page (linkedin.com with no path) is skipped."""
    seen, out = set(), []
    for s in sites:
        for u in re.split(r"[\s;,]+", s):
            label = social_platform(u)
            host, path = url_host(u), split_url(u).path.strip("/")
            key = (host, path.lower())
            if label and (path or host.count(".") > 1) and key not in seen:
                seen.add(key)
                out.append("%s: %s" % (label, u))
    return "; ".join(out)


def firm_common(firm):
    """Fields shared by the SEC and state firm records."""
    info = firm.find("Info")
    p1a = firm.find("FormInfo/Part1A")
    emp = adv = aum = None
    plans = mgmt = None
    sites = []
    if p1a is not None:
        a = p1a.find("Item5A")
        emp = to_int(a.get("TtlEmp")) if a is not None else None
        b = p1a.find("Item5B")
        if b is not None:
            adv = to_int(b.get("Q5B1"))
        f = p1a.find("Item5F")
        if f is not None:
            aum = to_int(f.get("Q5F2C"))
        g = p1a.find("Item5G")
        if g is not None and g.attrib:
            plans = g.get("Q5G1") == "Y"
            mgmt = g.get("Q5G2") == "Y"
        sites = [w.text.strip() for w in p1a.findall("Item1/WebAddrs/WebAddr") if w.text and w.text.strip()]
    linkedin = next((s for s in sites if "linkedin.com" in s.lower()), "")
    own = [s for s in sites if not re.search(r"linkedin|facebook|twitter|x\.com|instagram|youtube", s, re.I)]
    return {
        "crd": info.get("FirmCrdNb"),
        "name": (info.get("BusNm") or info.get("LegalNm") or "").strip(),
        "legal_name": (info.get("LegalNm") or "").strip(),
        "employees": emp, "adv_staff": adv, "aum": aum,
        "plans": plans, "manages_individuals": mgmt,
        "website": own[0] if own else "", "linkedin_url": linkedin, "socials": socials_field(sites),
    }


def iter_firms(path, kind, since):
    """Yield one dict per firm whose first registration falls on/after `since`."""
    gen_on = None
    with open_xml(path) as fh:
        for ev, el in ET.iterparse(fh, events=("start", "end")):
            if ev == "start":
                if gen_on is None and el.get("GenOn"):
                    gen_on = pdate(el.get("GenOn"))
                continue
            if el.tag != "Firm":
                continue
            row = None
            try:
                row = parse_firm(el, kind, since)
            finally:
                el.clear()
            if row:
                yield row


def parse_firm(el, kind, since):
    if kind == "sec":
        rg = el.find("Rgstn")
        if rg is None or rg.get("St") != "APPROVED" or rg.get("FirmType") != "Registered":
            return None
        d = pdate(rg.get("Dt"))
        if d is None or d < since:
            return None
        row = firm_common(el)
        addr = el.find("MainAddr")
        row.update(regulator="SEC", reg_date=d.isoformat(), reg_status=rg.get("St"),
                   phone=addr.get("PhNb", "") if addr is not None else "",
                   city=(addr.get("City", "") if addr is not None else "").title(),
                   state=addr.get("State", "") if addr is not None else "")
        return row
    # state: earliest approval across states
    dts = []
    states = []
    for r in el.findall("StateRgstn/Rgltrs/Rgltr"):
        if r.get("St") == "APPROVED" and pdate(r.get("Dt")):
            dts.append(pdate(r.get("Dt")))
            states.append(r.get("Cd"))
    if not dts:
        return None
    d = min(dts)
    if d < since:
        return None
    row = firm_common(el)
    addr = el.find("MainAddr")
    home = el.find("FormInfo/Part1A/Item3C")
    row.update(regulator="STATE:" + ",".join(sorted(set(states))), reg_date=d.isoformat(), reg_status="APPROVED",
               phone=addr.get("PhNb", "") if addr is not None else "", city="",
               state=(home.get("StateCD") if home is not None else "") or states[0])
    return row


def feed_date(path):
    with open_xml(path) as fh:
        for ev, el in ET.iterparse(fh, events=("start",)):
            return pdate(el.get("GenOn"))


def flag_maybe_not_new(rows):
    """Brand-new firms get high CRD numbers. A CRD far below the pack suggests an older firm that
    switched regulator. Fence = Q1 - 1.5*IQR of the window's CRDs."""
    crds = sorted(int(r["crd"]) for r in rows)
    if len(crds) < 8:
        for r in rows:
            r["maybe_not_new"] = False
        return
    q = statistics.quantiles(crds, n=4)
    fence = q[0] - 1.5 * (q[2] - q[0])
    for r in rows:
        r["maybe_not_new"] = int(r["crd"]) < fence


# ----------------------------------------------------------------------------- people
def is_large_bd(org):
    o = (org or "").upper() + " "
    return any(k in o for k in LARGE_BD)


def iter_indvl_xml(path):
    if path.endswith(".zip"):
        with zipfile.ZipFile(path) as z:
            for n in sorted(z.namelist()):
                if n.lower().endswith(".xml"):
                    with z.open(n) as fh:
                        yield fh
    else:
        with open(path, "rb") as fh:
            yield fh


def load_people(path, crds):
    """crd -> list of person dicts (current employees of candidate firms)."""
    out = {}
    for fh in iter_indvl_xml(path):
        for ev, el in ET.iterparse(fh, events=("end",)):
            if el.tag != "Indvl":
                continue
            cur = [c for c in el.findall("CrntEmps/CrntEmp") if c.get("orgPK") in crds]
            if cur:
                info = el.find("Info")
                name = " ".join(x for x in (info.get("firstNm"), info.get("midNm"), info.get("lastNm")) if x).title()
                starts = [pdate(r.get("stDt")) for c in cur for r in c.findall("CrntRgstns/CrntRgstn")]
                starts = [s for s in starts if s]
                prevs = []
                for p in el.findall("PrevRgstns/PrevRgstn"):
                    prevs.append((p.get("orgNm", ""), pdate(p.get("regEndDt"))))
                desig = "; ".join(d.get("dsgntnNm") for d in el.findall("Dsgntns/Dsgntn") if d.get("dsgntnNm"))
                person = {"name": name, "designations": desig, "link": info.get("link", ""),
                          "start": min(starts) if starts else None, "prevs": prevs}
                for c in cur:
                    out.setdefault(c.get("orgPK"), []).append(person)
            el.clear()
    return out


def summarize_people(people, reg_date):
    """Pick a founder (breakaway first, else earliest registered) and the breakaway signal."""
    res = {k: "" for k in PEOPLE_FIELDS}
    res["breakaway"] = False
    if not people:
        return res
    ref = pdate(reg_date)
    best = None
    for p in people:
        p["bd_prev"] = None
        for org, end in sorted(p["prevs"], key=lambda x: x[1] or date.min, reverse=True):
            # large BD, left within a year before the firm registered (or after)
            if is_large_bd(org) and end and ref and end >= ref - timedelta(days=365):
                p["bd_prev"] = (org, end)
                break
        key = (p["bd_prev"] is not None, -(p["start"] or date.max).toordinal())
        if best is None or key > best[0]:
            best = (key, p)
    p = best[1]
    res["founder_name"] = p["name"]
    res["founder_designations"] = p["designations"]
    res["people"] = "; ".join(x["name"] for x in people)
    if p["bd_prev"]:
        res.update(prior_firm=p["bd_prev"][0].title(), prior_firm_end=p["bd_prev"][1].isoformat(), breakaway=True)
    else:
        last = max((x for x in p["prevs"] if x[1]), key=lambda x: x[1], default=None)
        if last:
            res.update(prior_firm=last[0].title(), prior_firm_end=last[1].isoformat())
    return res


# ----------------------------------------------------------------------------- main
def write_csv(path, rows, fields):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def apply_filter(rows, max_staff, require_services=True):
    keep = []
    for r in rows:
        n = r["employees"]
        if n is None or not (1 <= n <= max_staff):
            continue
        if require_services and not (r["plans"] or r["manages_individuals"]):
            continue
        keep.append(r)
    return keep


def merge_sec_over_state(sec, state):
    sec_crds = {r["crd"] for r in sec}
    return sec + [r for r in state if r["crd"] not in sec_crds]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--contact", default="", help="your email; goes in the User-Agent for SEC downloads")
    ap.add_argument("--days", type=int, default=30, help="registered within this many days of the feed date")
    ap.add_argument("--max-staff", type=int, default=5)
    ap.add_argument("--raw-dir", default=os.path.join(HERE, "data", "raw"))
    ap.add_argument("--out-dir", default=os.path.join(HERE, "data", "out"))
    ap.add_argument("--only-unseen", action="store_true", help="skip firms listed by an earlier run")
    ap.add_argument("--skip-people", action="store_true", help="skip the 1 GB representatives file")
    a = ap.parse_args(argv)
    if not a.contact:
        print("warning: no --contact; the SEC asks automated downloads to name a contact email", file=sys.stderr)

    files = ensure_files(a.raw_dir, a.contact)
    os.makedirs(a.out_dir, exist_ok=True)
    ref = feed_date(files["sec"])
    since = ref - timedelta(days=a.days)
    print("feed date %s, window starts %s" % (ref, since))

    sec = list(iter_firms(files["sec"], "sec", since))
    state = list(iter_firms(files["state"], "state", since))
    rows = merge_sec_over_state(sec, state)
    flag_maybe_not_new(rows)
    rows.sort(key=lambda r: r["reg_date"], reverse=True)
    write_csv(os.path.join(a.out_dir, "01_raw.csv"), rows, RAW_FIELDS)
    print("01_raw: %d new firms (%d SEC, %d state)" % (len(rows), len(sec), len(state)))

    cands = apply_filter(rows, a.max_staff)
    print("02_candidates: %d after 1-%d staff + planning/portfolio-mgmt filter" % (len(cands), a.max_staff))

    seen_path = os.path.join(a.out_dir, "seen_crds.txt")
    seen = set(open(seen_path).read().split()) if os.path.exists(seen_path) else set()
    if a.only_unseen:
        cands = [r for r in cands if r["crd"] not in seen]
        print("   %d unseen" % len(cands))

    people = {} if a.skip_people else load_people(files["indvl"], {r["crd"] for r in cands})
    for r in cands:
        r.update(summarize_people(people.get(r["crd"], []), r["reg_date"]))
    write_csv(os.path.join(a.out_dir, "02_candidates.csv"), cands, RAW_FIELDS + PEOPLE_FIELDS)
    print("   %d with a named person, %d breakaway" % (
        sum(1 for r in cands if r["founder_name"]), sum(1 for r in cands if r["breakaway"])))
    with open(seen_path, "w") as f:
        f.write("\n".join(sorted(seen | {r["crd"] for r in cands})))
    return cands


if __name__ == "__main__":
    main()
