"""Runtime-closure SBOM (CycloneDX 1.5) and CVE report for a ROS node image.

    python -m lazarus.sbom <image> <node-binary> <ubuntu-version> <out.json>
    python -m lazarus.sbom --fetch-kev
    python -m lazarus.sbom --summary reports/sbom.md name=file.json ...

Standard library only. Docker (with DOCKER_CONFIG set) and network access are
needed for a run; the pure functions below are tested offline on fixtures.
"""
import argparse
import json
import re
import subprocess
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

OSV = "https://api.osv.dev/v1"
KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
KEV_PATH = Path("data/kev.json")
CACHE = Path("data/osv")
CLASSES = ("fixed-free", "fixed-pro", "no-fix")

# Runs inside the image. Sections: ##LDD raw ldd output, ##OWN one line per
# resolved library (path, tab, dpkg -S owner line), ##PKG dpkg-query rows.
SCRIPT = r"""
for s in /opt/ros/*/setup.bash /ws/devel/setup.bash /ws/install/setup.bash; do
  [ -f "$s" ] && . "$s"
done
libs() { ldd "$1" | awk '/=>/ {print $3} !/=>/ && $1 ~ /^\// {print $1}' | sort -u; }
own() {
  for q in "$1" "$(readlink -f "$1")" "/usr$1"; do
    o=$(dpkg -S "$q" 2>/dev/null | grep -v '^diversion' | head -1)
    [ -n "$o" ] && { echo "$o"; return; }
  done
}
echo '##LDD'
ldd "$1"
echo '##OWN'
libs "$1" | while read -r p; do
  [ -e "$p" ] || continue
  printf '%s\t%s\n' "$p" "$(own "$p")"
done
echo '##PKG'
libs "$1" | while read -r p; do
  o=$(own "$p"); [ -n "$o" ] && echo "${o%%: *}"
done | sort -u | xargs -r dpkg-query -W -f='${Package}\t${Version}\t${Source}\t${Architecture}\n'
"""


# ---- Debian version ordering -------------------------------------------

def _order(c):
    if c == "~":
        return -1
    if c == "":
        return 0
    if c.isalpha():
        return ord(c)
    return ord(c) + 256


def _cmp_part(a, b):
    while a or b:
        # non-digit prefix
        i = 0
        while i < len(a) and not a[i].isdigit():
            i += 1
        j = 0
        while j < len(b) and not b[j].isdigit():
            j += 1
        pa, pb = a[:i], b[:j]
        a, b = a[i:], b[j:]
        for k in range(max(len(pa), len(pb))):
            x = _order(pa[k] if k < len(pa) else "")
            y = _order(pb[k] if k < len(pb) else "")
            if x != y:
                return -1 if x < y else 1
        i = 0
        while i < len(a) and a[i].isdigit():
            i += 1
        j = 0
        while j < len(b) and b[j].isdigit():
            j += 1
        na, nb = int(a[:i] or 0), int(b[:j] or 0)
        a, b = a[i:], b[j:]
        if na != nb:
            return -1 if na < nb else 1
    return 0


def _split(v):
    epoch = 0
    if ":" in v:
        e, v = v.split(":", 1)
        epoch = int(e)
    rev = ""
    if "-" in v:
        v, rev = v.rsplit("-", 1)
    return epoch, v, rev


def deb_cmp(a, b):
    """Debian version comparison: -1, 0 or 1."""
    ea, ua, ra = _split(a)
    eb, ub, rb = _split(b)
    if ea != eb:
        return -1 if ea < eb else 1
    return _cmp_part(ua, ub) or _cmp_part(ra, rb)


# ---- Parsing the in-image inspection -----------------------------------

def parse_ldd(text):
    """Resolved library paths from ldd output (sorted, unique)."""
    paths = set()
    for line in text.splitlines():
        m = re.match(r"\s*\S+ => (/\S+)", line) or re.match(r"\s*(/\S+) \(0x", line)
        if m:
            paths.add(m.group(1))
    return sorted(paths)


def _source(field, name, version):
    """(source name, source version) from a dpkg Source field."""
    field = field.strip()
    if not field:
        return name, version
    m = re.match(r"(\S+)(?: \((\S+)\))?$", field)
    return m.group(1), m.group(2) or version


def parse_inspect(text):
    """Split the in-image output into (components, unowned library paths)."""
    sec, own, pkg = None, [], {}
    for line in text.splitlines():
        if line.startswith("##"):
            sec = line[2:].strip()
            continue
        if sec == "OWN" and line.strip():
            path, _, owner = line.partition("\t")
            own.append((path, owner.split(": ")[0].strip()))
        elif sec == "PKG" and line.strip():
            f = (line.split("\t") + ["", "", "", ""])[:4]
            pkg[f[0]] = f
    comps, unowned, seen = [], [], set()
    for path, owner in own:
        if not owner:
            unowned.append(path)
            continue
        name = owner.split(":")[0]
        if name not in pkg:
            unowned.append(path)
            continue
        if name in seen:
            for c in comps:
                if c["name"] == name:
                    c["files"].append(path)
            continue
        seen.add(name)
        _, ver, src, arch = pkg[name]
        sname, sver = _source(src, name, ver)
        comps.append({"name": name, "version": ver, "arch": arch,
                      "source": sname, "source_version": sver,
                      "files": [path]})
    comps.sort(key=lambda c: c["name"])
    return comps, sorted(unowned)


def covered(comp):
    """OSV has no feed for ROS packages (they come from packages.ros.org)."""
    return not comp["name"].startswith("ros-")


# ---- OSV records and classification ------------------------------------

def cve_ids(rec):
    ids = [x for k in ("upstream", "aliases", "related") for x in rec.get(k, [])
           if re.fullmatch(r"CVE-\d+-\d+", x)]
    if re.fullmatch(r"(UBUNTU-)?CVE-\d+-\d+", rec["id"]):
        ids.append(rec["id"].replace("UBUNTU-", ""))
    return sorted(set(ids)) or [rec["id"]]


def fixed_for(rec, source, ecosystem, installed):
    """Lowest fixed version above `installed` in this record, else None."""
    best = None
    for aff in rec.get("affected", []):
        pkg = aff.get("package", {})
        if pkg.get("name") != source or pkg.get("ecosystem") != ecosystem:
            continue
        for rng in aff.get("ranges", []):
            for ev in rng.get("events", []):
                v = ev.get("fixed")
                if v and deb_cmp(v, installed) > 0:
                    if best is None or deb_cmp(v, best) < 0:
                        best = v
    return best


def classify(source, installed, free_ecosystem, pro_ecosystem, free_recs, pro_recs):
    """Per-CVE class for one source package.

    Returns {cve: {"class", "fixed", "records"}}. A CVE is `fixed-free` when
    the free feed lists a fixed version newer than the installed one, else
    `fixed-pro` when the Pro feed does, else `no-fix`.
    """
    out = {}
    for eco, recs in ((free_ecosystem, free_recs), (pro_ecosystem, pro_recs)):
        for rec in recs:
            fx = fixed_for(rec, source, eco, installed)
            for cve in cve_ids(rec):
                e = out.setdefault(cve, {"free": None, "pro": None, "records": set()})
                e["records"].add(rec["id"])
                key = "free" if eco == free_ecosystem else "pro"
                if fx and (e[key] is None or deb_cmp(fx, e[key]) < 0):
                    e[key] = fx
    res = {}
    for cve, e in out.items():
        if e["free"]:
            cls, fixed = "fixed-free", e["free"]
        elif e["pro"]:
            cls, fixed = "fixed-pro", e["pro"]
        else:
            cls, fixed = "no-fix", None
        res[cve] = {"class": cls, "fixed": fixed, "records": sorted(e["records"])}
    return res


# ---- Network -----------------------------------------------------------

def _post(url, body):
    req = urllib.request.Request(url, json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def osv_ids(queries):
    """queries: [(source, version, ecosystem)] -> [set of ids] in order."""
    results = [set() for _ in queries]
    pending = [(i, None) for i in range(len(queries))]
    while pending:
        batch, pending = pending[:500], pending[500:]
        body = {"queries": []}
        for i, tok in batch:
            s, v, e = queries[i]
            q = {"package": {"name": s, "ecosystem": e}, "version": v}
            if tok:
                q["page_token"] = tok
            body["queries"].append(q)
        resp = _post(OSV + "/querybatch", body)
        for (i, _), r in zip(batch, resp["results"]):
            results[i].update(v["id"] for v in r.get("vulns", []))
            if r.get("next_page_token"):
                pending.append((i, r["next_page_token"]))
    return results


def osv_get(vid):
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / (vid + ".json")
    if f.exists():
        return json.loads(f.read_text())
    with urllib.request.urlopen(f"{OSV}/vulns/{vid}", timeout=60) as r:
        data = json.load(r)
    f.write_text(json.dumps(data))
    return data


def fetch_kev():
    KEV_PATH.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(KEV_URL, timeout=60) as r:
        KEV_PATH.write_bytes(r.read())
    return json.loads(KEV_PATH.read_text())


def load_kev(path=KEV_PATH):
    """Set of CVE ids in the CISA KEV catalogue JSON."""
    data = json.loads(Path(path).read_text())
    return {v["cveID"] for v in data.get("vulnerabilities", [])}


# ---- Analysis and CycloneDX --------------------------------------------

def purl(c, ubuntu):
    return f"pkg:deb/ubuntu/{c['name']}@{c['version']}?arch={c['arch']}&distro=ubuntu-{ubuntu}"


def build_bom(image, binary, ubuntu, comps, unowned, findings, kev, now):
    """CycloneDX 1.5 dict. findings: {(source, version): {cve: info}}."""
    components = []
    for c in comps:
        props = [{"name": "lazarus:source", "value": c["source"]},
                 {"name": "lazarus:source-version", "value": c["source_version"]},
                 {"name": "lazarus:osv-covered", "value": str(covered(c)).lower()}]
        components.append({"type": "library", "bom-ref": purl(c, ubuntu),
                           "name": c["name"], "version": c["version"],
                           "purl": purl(c, ubuntu), "properties": props})
    vulns = []
    for (src, sver), per in sorted(findings.items()):
        refs = [purl(c, ubuntu) for c in comps
                if c["source"] == src and c["source_version"] == sver]
        for cve, info in sorted(per.items()):
            vulns.append({
                "id": cve,
                "source": {"name": "OSV.dev", "url": f"{OSV}/vulns/{info['records'][0]}"},
                "affects": [{"ref": r} for r in refs],
                "properties": [
                    {"name": "lazarus:class", "value": info["class"]},
                    {"name": "lazarus:fixed", "value": info["fixed"] or ""},
                    {"name": "lazarus:source-package", "value": src},
                    {"name": "lazarus:exploited", "value": str(cve in kev).lower()}],
            })
    return {
        "bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1,
        "metadata": {
            "timestamp": now,
            "component": {"type": "container", "name": image, "version": "ubuntu-" + ubuntu,
                          "properties": [{"name": "lazarus:node-binary", "value": binary}]},
            "properties": [{"name": "lazarus:unowned-library", "value": p} for p in unowned]},
        "components": components,
        "vulnerabilities": vulns,
    }


def analyse(comps, ubuntu, ids_for, get, kev):
    """Findings for every covered source package. ids_for/get are injectable."""
    free, pro = f"Ubuntu:{ubuntu}:LTS", f"Ubuntu:Pro:{ubuntu}:LTS"
    sources = sorted({(c["source"], c["source_version"]) for c in comps if covered(c)})
    queries = [(s, v, e) for s, v in sources for e in (free, pro)]
    ids = ids_for(queries)
    all_ids = sorted(set().union(*ids)) if ids else []
    with ThreadPoolExecutor(8) as ex:
        recs = dict(zip(all_ids, ex.map(get, all_ids)))
    findings = {}
    for k, (s, v) in enumerate(sources):
        fr = [recs[i] for i in ids[2 * k]]
        pr = [recs[i] for i in ids[2 * k + 1]]
        res = classify(s, v, free, pro, fr, pr)
        if res:
            findings[(s, v)] = res
    return findings


# ---- Summary -----------------------------------------------------------

def _prop(obj, name):
    return next((p["value"] for p in obj.get("properties", []) if p["name"] == name), "")


def summarise(bom):
    vulns = bom["vulnerabilities"]
    n = {c: sum(1 for v in vulns if _prop(v, "lazarus:class") == c) for c in CLASSES}
    comps = bom["components"]
    return {
        "packages": len(comps),
        "uncovered": sum(1 for c in comps if _prop(c, "lazarus:osv-covered") == "false"),
        "unowned": sum(1 for p in bom["metadata"]["properties"]
                       if p["name"] == "lazarus:unowned-library"),
        "cves": len(vulns), **n,
        "kev": sum(1 for v in vulns if _prop(v, "lazarus:exploited") == "true"),
        "kev_ids": sorted({v["id"] for v in vulns if _prop(v, "lazarus:exploited") == "true"}),
    }


def write_summary(out, items):
    rows = [(name, summarise(json.loads(Path(p).read_text()))) for name, p in items]
    lines = ["# SBOM and CVE summary", "",
             "Findings are (source package, CVE) pairs from OSV.dev for the installed "
             "version, Ubuntu LTS and Ubuntu Pro feeds. KEV = in the CISA KEV catalogue.", "",
             "| Image | packages | not covered by OSV | unowned libs | CVEs | fixed in free updates "
             "| fixed only in Pro | no fix | in KEV |",
             "|---|---|---|---|---|---|---|---|---|"]
    for name, s in rows:
        lines.append(f"| {name} | {s['packages']} | {s['uncovered']} | {s['unowned']} | {s['cves']} "
                     f"| {s['fixed-free']} | {s['fixed-pro']} | {s['no-fix']} | {s['kev']} |")
    lines.append("")
    for name, s in rows:
        lines.append(f"- {name} KEV ids: {', '.join(s['kev_ids']) or 'none'}")
    Path(out).write_text("\n".join(lines) + "\n")


# ---- CLI ---------------------------------------------------------------

def inspect_image(image, binary):
    r = subprocess.run(["docker", "run", "--rm", "--entrypoint", "bash", image,
                        "-c", SCRIPT, "bash", binary],
                       capture_output=True, text=True)
    if r.returncode != 0 or "##LDD" not in r.stdout:
        sys.exit(f"inspect failed for {image}: {r.stderr.strip()[:300]}")
    return parse_inspect(r.stdout)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("args", nargs="*")
    ap.add_argument("--fetch-kev", action="store_true")
    ap.add_argument("--kev", default=str(KEV_PATH))
    ap.add_argument("--summary", metavar="OUT.md")
    a = ap.parse_args(argv)
    if a.fetch_kev:
        print(f"KEV: {len(fetch_kev()['vulnerabilities'])} entries")
        return 0
    if a.summary:
        write_summary(a.summary, [x.split("=", 1) for x in a.args])
        return 0
    if len(a.args) != 4:
        ap.error("need <image> <node-binary> <ubuntu-version> <out.json>")
    image, binary, ubuntu, out = a.args
    kev = load_kev(a.kev)
    comps, unowned = inspect_image(image, binary)
    findings = analyse(comps, ubuntu, osv_ids, osv_get, kev)
    import datetime
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    bom = build_bom(image, binary, ubuntu, comps, unowned, findings, kev, now)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(bom, indent=1) + "\n")
    print(json.dumps({k: v for k, v in summarise(bom).items() if k != "kev_ids"}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
