"""Equivalence oracle: do ROS 2 runs behave like ROS 1 runs?

Usage: python -m lazarus.oracle CASE [--runs runs] [--reports reports]
                                     [--cand ros2] [--name NAME]
                                     [--band-only]

Judges runs/<case>/<cand>_<i>/ against runs/<case>/ros1_<i>/. Each run dir
holds a bag (ROS 1 .bag or rosbag2) with /slam_out_pose and /map, and an
interface.txt (`rosnode info` / `ros2 node info` output).

Exit code: PASS 0, FAIL 1, INCONCLUSIVE 2, error 3.
"""

from __future__ import annotations

import argparse
import difflib
import itertools
import json
import math
import re
import sys
from pathlib import Path

import numpy as np
from rosbags.highlevel import AnyReader
from rosbags.typesys import Stores, get_typestore

POSE_METRICS = ("unmatched", "ate_rms", "ate_max", "yaw_rms", "rpe_rms")
MAP_METRICS = ("geometry", "occ_disagree", "known_disagree")
METRICS = POSE_METRICS + MAP_METRICS
RPE_STEP = 10
INCONCLUSIVE_CELLS = 10
OCC_THRESHOLD = 50
DEFAULT_RES = 0.05


# --------------------------------------------------------------- loading

def find_bag(run: Path) -> Path | None:
    bags = sorted(run.glob("*.bag"))
    if bags:
        return bags[0]
    if (run / "metadata.yaml").exists():
        return run
    for sub in sorted(p for p in run.iterdir() if p.is_dir()):
        if (sub / "metadata.yaml").exists():
            return sub
    return None


def _yaw(q) -> float:
    return math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))


def load_run(run: Path) -> dict:
    """Return {name, poses (stamps_ns int64, Nx3 x,y,yaw) or None, map, iface}."""
    out = {"name": run.name, "poses": None, "map": None, "iface": None,
           "n_maps": 0}
    iface = run / "interface.txt"
    if iface.exists():
        out["iface"] = iface.read_text()
    bag = find_bag(run)
    if bag is None:
        return out
    poses, last_map = [], None
    ts = get_typestore(Stores.ROS2_JAZZY)
    with AnyReader([bag], default_typestore=ts) as reader:
        conns = [c for c in reader.connections
                 if c.topic in ("/slam_out_pose", "/map")]
        for conn, _t, raw in reader.messages(connections=conns):
            msg = reader.deserialize(raw, conn.msgtype)
            if conn.topic == "/slam_out_pose":
                p = msg.pose
                st = msg.header.stamp
                poses.append((st.sec * 10**9 + st.nanosec, p.position.x,
                              p.position.y, _yaw(p.orientation)))
            else:
                last_map = msg
                out["n_maps"] += 1
    if poses:
        # stamps stay int64: float64 cannot hold ns stamps exactly
        out["poses"] = (np.array([p[0] for p in poses], dtype=np.int64),
                        np.array([p[1:] for p in poses], dtype=float))
    if last_map is not None:
        i = last_map.info
        o = i.origin
        out["map"] = {
            "res": float(i.resolution), "w": int(i.width), "h": int(i.height),
            "ox": float(o.position.x), "oy": float(o.position.y),
            "oyaw": _yaw(o.orientation),
            "data": np.asarray(last_map.data, dtype=np.int16)
                      .reshape(int(i.height), int(i.width)),
        }
    return out


# --------------------------------------------------------------- metrics

def _wrap(a):
    return (a + np.pi) % (2 * np.pi) - np.pi


def pose_metrics(a, b) -> dict:
    nan = float("nan")
    res = {k: nan for k in POSE_METRICS}
    if a is None or b is None:
        res["unmatched"] = 1.0
        return res
    sa, ia = np.unique(a[0], return_index=True)
    sb, ib = np.unique(b[0], return_index=True)
    common, ca, cb = np.intersect1d(sa, sb, return_indices=True)
    res["unmatched"] = 1.0 - len(common) / max(len(sa), len(sb))
    if len(common) == 0:
        return res
    A = np.column_stack([common.astype(float), a[1][ia[ca]]])
    B = np.column_stack([common.astype(float), b[1][ib[cb]]])
    d = A[:, 1:3] - B[:, 1:3]
    dist = np.hypot(d[:, 0], d[:, 1])
    res["ate_rms"] = float(np.sqrt(np.mean(dist ** 2)))
    res["ate_max"] = float(dist.max())
    res["yaw_rms"] = float(np.degrees(
        np.sqrt(np.mean(_wrap(A[:, 3] - B[:, 3]) ** 2))))
    if len(common) > RPE_STEP:
        def rel(P):
            i, j = slice(0, -RPE_STEP), slice(RPE_STEP, None)
            c, s = np.cos(P[i, 3]), np.sin(P[i, 3])
            dx, dy = P[j, 1] - P[i, 1], P[j, 2] - P[i, 2]
            return c * dx + s * dy, -s * dx + c * dy, _wrap(P[j, 3] - P[i, 3])
        ax, ay, ath = rel(A)
        bx, by, _ = rel(B)
        # translation of inv(dA) * dB
        c, s = np.cos(ath), np.sin(ath)
        ex = c * (bx - ax) + s * (by - ay)
        ey = -s * (bx - ax) + c * (by - ay)
        res["rpe_rms"] = float(np.sqrt(np.mean(ex ** 2 + ey ** 2)))
    return res


def pose_counts(a, b) -> dict:
    """Stamps only in a, only in b, and in both (a, b: poses tuples or None)."""
    sa = set() if a is None else set(a[0].tolist())
    sb = set() if b is None else set(b[0].tolist())
    return {"only_ref": len(sa - sb), "only_cand": len(sb - sa),
            "common": len(sa & sb)}


def _pad(x: np.ndarray, shape) -> np.ndarray:
    out = np.full(shape, -1, dtype=x.dtype)
    out[:x.shape[0], :x.shape[1]] = x
    return out


def map_metrics(a: dict | None, b: dict | None) -> dict:
    nan = float("nan")
    res = {k: nan for k in MAP_METRICS}
    if a is None or b is None:
        return res
    fields = ("w", "h", "res", "ox", "oy", "oyaw")
    res["geometry"] = float(sum(
        not math.isclose(a[f], b[f], rel_tol=0, abs_tol=1e-9) for f in fields))
    shape = (max(a["h"], b["h"]), max(a["w"], b["w"]))
    da, db = _pad(a["data"], shape), _pad(b["data"], shape)

    def frac(ma, mb):
        union = (ma | mb).sum()
        return float((ma ^ mb).sum() / union) if union else 0.0

    res["occ_disagree"] = frac(da >= OCC_THRESHOLD, db >= OCC_THRESHOLD)
    res["known_disagree"] = frac(da >= 0, db >= 0)
    return res


def compare(a: dict, b: dict) -> dict:
    m = pose_metrics(a["poses"], b["poses"])
    m.update(map_metrics(a["map"], b["map"]))
    m.update(pose_counts(a["poses"], b["poses"]))
    return m


FAMILIES = {"pose": POSE_METRICS, "map": MAP_METRICS}


def floors(res: float) -> dict:
    return {"unmatched": 0.01, "geometry": 0.0, "ate_rms": 0.5 * res,
            "rpe_rms": 0.5 * res, "ate_max": res, "yaw_rms": 0.5,
            "occ_disagree": 0.01, "known_disagree": 0.01}


def worst(pairs: list[dict]) -> dict:
    """Per-metric max over pairs; NaN if any pair is NaN; NaN if no pairs."""
    out = {}
    for k in METRICS:
        vals = [p[k] for p in pairs]
        out[k] = float("nan") if not vals or any(math.isnan(v) for v in vals) \
            else max(vals)
    return out


# ------------------------------------------------------------- interface

INFRA_TOPICS = {"/rosout", "/rosout_agg", "/parameter_events", "/clock"}
INFRA_SERVICE_SUFFIX = (
    "/get_loggers", "/set_logger_level", "/describe_parameters",
    "/get_parameter_types", "/get_parameters", "/list_parameters",
    "/set_parameters", "/set_parameters_atomically", "/get_type_description",
)
_TYPE_RE = re.compile(r"^(\w+)/(?:msg|srv|action)/")
_R2_SECTIONS = {"Subscribers": "sub", "Publishers": "pub",
                "Service Servers": "srv", "Service Clients": None,
                "Action Servers": None, "Action Clients": None}
_R1_SECTIONS = {"Publications": "pub", "Subscriptions": "sub",
                "Services": "srv"}


def _norm_type(t: str) -> str:
    return _TYPE_RE.sub(r"\1/", t.strip())


def normalise_interface(text: str) -> list[str]:
    """Canonical sorted lines `pub|sub|srv /name [pkg/Type]` from node info."""
    ros1 = bool(re.search(r"^\s*Node \[|^Publications:", text, re.M))
    kind = None
    items = set()

    def add(k, name, typ=None):
        name = name if name.startswith("/") else "/" + name
        if k == "srv":
            if name.endswith(INFRA_SERVICE_SUFFIX):
                return
            items.add(f"srv {name}")
            return
        if name in INFRA_TOPICS:
            return
        items.add(f"{k} {name} {_norm_type(typ)}" if typ else f"{k} {name}")

    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        if ros1:
            m = re.match(r"^(\w+):\s*$", s)
            if m and not s.startswith("*"):
                kind = _R1_SECTIONS.get(m.group(1))
                continue
            if s.startswith("*") and kind:
                m = re.match(r"^\*\s*(\S+)\s*(?:\[(.+?)\])?\s*$", s)
                if m:
                    add(kind, m.group(1), m.group(2))
            elif not s.startswith("*") and s.endswith(":") is False \
                    and not line.startswith(" "):
                kind = None  # e.g. "contacting node ...", "Pid: 1"
        else:
            m = re.match(r"^([A-Za-z ]+):\s*$", s)
            if m and m.group(1) in _R2_SECTIONS:
                kind = _R2_SECTIONS[m.group(1)]
                continue
            if kind and ":" in s:
                name, typ = s.split(":", 1)
                add(kind, name.strip(), typ.strip() if kind != "srv" else None)
    return sorted(items)


def interface_diff(ref: str | None, cand: str | None) -> list[str]:
    if ref is None or cand is None:
        return ["missing interface.txt in "
                + ("ref" if ref is None else "cand")]
    a, b = normalise_interface(ref), normalise_interface(cand)
    return list(difflib.unified_diff(a, b, "ros1", "cand", lineterm="", n=0))


# --------------------------------------------------------------- verdict

def run_summary(runs: list[dict], scans: int | None) -> list[dict]:
    return [{"run": r["name"],
             "poses": 0 if r["poses"] is None else int(len(r["poses"][0])),
             "maps": r["n_maps"], "scans_fed": scans} for r in runs]


def judge(ref: list[dict], cand: list[dict], scans: int | None = None) -> dict:
    res = DEFAULT_RES
    for r in ref:
        if r["map"]:
            res = r["map"]["res"]
            break
    fl = floors(res)
    band_pairs = [compare(a, b) for a, b in itertools.combinations(ref, 2)]
    band = worst(band_pairs) if band_pairs else {k: 0.0 for k in METRICS}
    cross = [{"ref": a["name"], "cand": b["name"], **compare(a, b)}
             for a in ref for b in cand]
    cw = worst(cross)
    tol = {}
    for k in METRICS:
        tol[k] = float("nan") if math.isnan(band[k]) else max(band[k], fl[k])
    ok = {k: bool(cw[k] <= tol[k]) for k in METRICS}  # NaN -> False
    idiff = []
    for c in cand:
        d = interface_diff(ref[0]["iface"], c["iface"])
        if d:
            idiff.append({"cand": c["name"], "diff": d})
    iface_ok = not idiff
    failed = [f for f, ks in FAMILIES.items() if not all(ok[k] for k in ks)]
    if not iface_ok:
        failed.append("interface")
    band_rms = band["ate_rms"]
    if math.isnan(band_rms) or band_rms > INCONCLUSIVE_CELLS * res:
        verdict = "INCONCLUSIVE"
    elif all(ok.values()) and iface_ok:
        verdict = "PASS"
    else:
        verdict = "FAIL"
    return {"verdict": verdict, "resolution": res, "floors": fl, "band": band,
            "tolerance": tol, "worst": cw, "ok": ok, "interface_ok": iface_ok,
            "failed_families": failed,
            "failed_metrics": [k for k in METRICS if not ok[k]],
            "interface_diff": idiff, "runs": run_summary(ref + cand, scans),
            "pairs": cross}


# --------------------------------------------------------------- reports

def write_md(path: Path, case: str, r: dict) -> None:
    L = [f"# Oracle report: {case}", "", f"**Verdict: {r['verdict']}**", "",
         f"Cell size {r['resolution']} m. ROS1 band ATE RMS "
         f"{r['band']['ate_rms']:.4g} m "
         f"(inconclusive above {INCONCLUSIVE_CELLS * r['resolution']:.4g} m).",
         "", "| metric | worst cand | band | floor | tolerance | ok |",
         "|---|---|---|---|---|---|"]
    for k in METRICS:
        L.append(f"| {k} | {r['worst'][k]:.4g} | {r['band'][k]:.4g} | "
                 f"{r['floors'][k]:.4g} | {r['tolerance'][k]:.4g} | "
                 f"{'yes' if r['ok'][k] else 'NO'} |")
    L += ["", f"Interface match: {'yes' if r['interface_ok'] else 'NO'}"]
    if r["failed_families"]:
        L += ["", "Failed metric families: " + ", ".join(r["failed_families"])
              + " (" + ", ".join(r["failed_metrics"]) + ")"]
    L += ["", "| run | poses | scans fed | maps |", "|---|---|---|---|"]
    for x in r["runs"]:
        fed = "-" if x["scans_fed"] is None else x["scans_fed"]
        L.append(f"| {x['run']} | {x['poses']} | {fed} | {x['maps']} |")
    L += ["", "| ref | cand | only ref | only cand | common |",
          "|---|---|---|---|---|"]
    for p in r["pairs"]:
        L.append(f"| {p['ref']} | {p['cand']} | {p['only_ref']} | "
                 f"{p['only_cand']} | {p['common']} |")
    for d in r["interface_diff"]:
        L += ["", f"`{d['cand']}`:", "```"] + d["diff"] + ["```"]
    path.write_text("\n".join(L) + "\n")


def write_png(path: Path, case: str, ref: list[dict], cand: list[dict],
              verdict: str) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    def draw_map(ax, run, title):
        ax.set_title(title, fontsize=8)
        m = run["map"]
        if m is None:
            return
        img = np.where(m["data"] < 0, 0.5, 1.0 - m["data"] / 100.0)
        ext = [m["ox"], m["ox"] + m["w"] * m["res"],
               m["oy"], m["oy"] + m["h"] * m["res"]]
        ax.imshow(img, cmap="gray", vmin=0, vmax=1, origin="lower", extent=ext)
        if run["poses"] is not None:
            ax.plot(run["poses"][1][:, 0], run["poses"][1][:, 1], "r-", lw=0.7)

    fig, axs = plt.subplots(2, 2, figsize=(12, 12))
    ax = axs[0, 0]
    ax.set_title("trajectories (grey ROS1, red cand)", fontsize=8)
    for r in ref:
        if r["poses"] is not None:
            ax.plot(r["poses"][1][:, 0], r["poses"][1][:, 1], color="0.5", lw=0.8)
    for c in cand:
        if c["poses"] is not None:
            ax.plot(c["poses"][1][:, 0], c["poses"][1][:, 1], "r--", lw=0.8)
    ax.set_aspect("equal")
    draw_map(axs[0, 1], ref[0], f"{ref[0]['name']} map")
    draw_map(axs[1, 0], cand[0], f"{cand[0]['name']} map")
    ax = axs[1, 1]
    ax.set_title("occupied: red cand only, blue ROS1 only", fontsize=8)
    a, b = ref[0]["map"], cand[0]["map"]
    if a is not None and b is not None:
        shape = (max(a["h"], b["h"]), max(a["w"], b["w"]))
        oa = _pad(a["data"], shape) >= OCC_THRESHOLD
        ob = _pad(b["data"], shape) >= OCC_THRESHOLD
        img = np.ones(shape + (3,))
        img[oa & ob] = 0.0
        img[oa & ~ob] = (0.2, 0.2, 1.0)
        img[~oa & ob] = (1.0, 0.2, 0.2)
        ax.imshow(img, origin="lower")
    fig.suptitle(f"{case}: {verdict}")
    fig.tight_layout()
    fig.savefig(path, dpi=90)
    plt.close(fig)


def scans_fed(case: str, prep_log: Path | None = None) -> int | None:
    """scan_kept from data/in/<case>/prep.log, if present."""
    log = prep_log or Path("data/in") / case / "prep.log"
    m = re.search(r"scan_kept:\s*(\d+)", log.read_text()) if log.exists() else None
    return int(m.group(1)) if m else None


def band_only(case: str, runs: Path, reports: Path, name: str,
              in_case: str | None, prefix: str = "ros1") -> dict:
    ref = [load_run(p) for p in sorted((runs / case).glob(f"{prefix}_*"))
           if p.is_dir()]
    if len(ref) < 2:
        raise FileNotFoundError(f"need at least 2 {prefix}_* runs in {runs / case}")
    res = next((r["map"]["res"] for r in ref if r["map"]), DEFAULT_RES)
    pairs = [{"a": a["name"], "b": b["name"], **compare(a, b)}
             for a, b in itertools.combinations(ref, 2)]
    out = {"case": case, "resolution": res, "band": worst(pairs),
           "runs": run_summary(ref, scans_fed(in_case or case)),
           "pairs": pairs}
    reports.mkdir(parents=True, exist_ok=True)
    (reports / f"{name}.json").write_text(
        json.dumps(_sanitise(out), indent=2, allow_nan=False) + "\n")
    L = [f"# {prefix} band: {case}", "", "| metric | band |", "|---|---|"]
    L += [f"| {k} | {out['band'][k]:.4g} |" for k in METRICS]
    L += ["", "| run | poses | scans fed | maps |", "|---|---|---|---|"]
    for x in out["runs"]:
        fed = "-" if x["scans_fed"] is None else x["scans_fed"]
        L.append(f"| {x['run']} | {x['poses']} | {fed} | {x['maps']} |")
    (reports / f"{name}.md").write_text("\n".join(L) + "\n")
    return out


def run_case(case: str, runs: Path, reports: Path, cand_prefix: str,
             name: str | None = None) -> dict:
    name = name or case
    cdir = runs / case
    ref_dirs = sorted(p for p in cdir.glob("ros1_*") if p.is_dir())
    cand_dirs = sorted(p for p in cdir.glob(f"{cand_prefix}_*") if p.is_dir())
    if not ref_dirs or not cand_dirs:
        raise FileNotFoundError(
            f"need ros1_* and {cand_prefix}_* run dirs in {cdir}")
    ref = [load_run(p) for p in ref_dirs]
    cand = [load_run(p) for p in cand_dirs]
    result = judge(ref, cand, scans_fed(case))
    reports.mkdir(parents=True, exist_ok=True)
    (reports / f"{name}.json").write_text(
        json.dumps(_sanitise(result), indent=2, allow_nan=False) + "\n")
    write_md(reports / f"{name}.md", name, result)
    write_png(reports / f"{name}.png", name, ref, cand, result["verdict"])
    return result


def _sanitise(o):
    if isinstance(o, float) and math.isnan(o):
        return None
    if isinstance(o, dict):
        return {k: _sanitise(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_sanitise(v) for v in o]
    return o


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("case")
    ap.add_argument("--runs", type=Path, default=Path("runs"))
    ap.add_argument("--reports", type=Path, default=Path("reports"))
    ap.add_argument("--cand", default="ros2",
                    help="run dir prefix to judge (default ros2)")
    ap.add_argument("--name", help="report basename (default: case)")
    ap.add_argument("--band-only", action="store_true",
                    help="report the ROS 1 band only, no verdict")
    ap.add_argument("--in-case", help="prep log case for --band-only")
    ap.add_argument("--prefix", default="ros1",
                    help="run dir prefix for --band-only (default ros1)")
    a = ap.parse_args(argv)
    try:
        if a.band_only:
            b = band_only(a.case, a.runs, a.reports, a.name or a.case,
                          a.in_case, a.prefix)
            print(f"{a.case}: band ate_rms {b['band']['ate_rms']:.4g} m")
            return 0
        r = run_case(a.case, a.runs, a.reports, a.cand, a.name)
    except Exception as e:  # noqa: BLE001
        print(f"error: {e}", file=sys.stderr)
        return 3
    print(f"{a.case}: {r['verdict']}")
    return {"PASS": 0, "FAIL": 1, "INCONCLUSIVE": 2}[r["verdict"]]


if __name__ == "__main__":
    sys.exit(main())
