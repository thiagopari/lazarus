"""Offline tests for lazarus.sbom: fixtures only, no network, no Docker."""
import json

from lazarus import sbom

FREE, PRO = "Ubuntu:24.04:LTS", "Ubuntu:Pro:24.04:LTS"


def rec(rid, eco, fixed=None, cve=None, name="glibc"):
    events = [{"introduced": "0"}] + ([{"fixed": fixed}] if fixed else [])
    r = {"id": rid, "affected": [{"package": {"name": name, "ecosystem": eco},
                                  "ranges": [{"type": "ECOSYSTEM", "events": events}]}]}
    if cve:
        r["upstream"] = [cve]
    return r


def test_deb_cmp():
    assert sbom.deb_cmp("1.0-1", "1.0-2") < 0
    assert sbom.deb_cmp("1.0~rc1-1", "1.0-1") < 0
    assert sbom.deb_cmp("2.39-0ubuntu8.9", "2.39-0ubuntu8.10") < 0
    assert sbom.deb_cmp("1:1.0", "2.0") > 0
    assert sbom.deb_cmp("1.0+esm1", "1.0") > 0
    assert sbom.deb_cmp("1.0-1ubuntu1", "1.0-1ubuntu1") == 0
    assert sbom.deb_cmp("1.10", "1.9") > 0


def test_parse_ldd():
    text = ("\tlinux-vdso.so.1 (0x00007ffd)\n"
            "\tlibm.so.6 => /lib/x86_64-linux-gnu/libm.so.6 (0x0000)\n"
            "\tlibx.so => not found\n"
            "\t/lib64/ld-linux-x86-64.so.2 (0x0000)\n")
    assert sbom.parse_ldd(text) == ["/lib/x86_64-linux-gnu/libm.so.6", "/lib64/ld-linux-x86-64.so.2"]


def test_parse_inspect_owned_unowned_and_source():
    text = ("##LDD\nx\n##OWN\n"
            "/lib/a.so\tliba1:amd64: /usr/lib/a.so\n"
            "/lib/b.so\tliba1:amd64: /usr/lib/b.so\n"
            "/ws/c.so\t\n"
            "##PKG\n"
            "liba1\t1.0-2\tsrca (1.0-1)\tamd64\n")
    comps, unowned = sbom.parse_inspect(text)
    assert unowned == ["/ws/c.so"]
    assert len(comps) == 1
    c = comps[0]
    assert (c["name"], c["source"], c["source_version"]) == ("liba1", "srca", "1.0-1")
    assert c["files"] == ["/lib/a.so", "/lib/b.so"]


def test_classify_three_classes():
    free = [rec("UBUNTU-CVE-1", FREE, "2.39-0ubuntu8.10", "CVE-2026-0001"),
            rec("UBUNTU-CVE-2", FREE, None, "CVE-2026-0002"),
            rec("UBUNTU-CVE-3", FREE, None, "CVE-2026-0003")]
    pro = [rec("UBUNTU-CVE-1", PRO, "2.39-0ubuntu8.10+esm1", "CVE-2026-0001"),
           rec("UBUNTU-CVE-2", PRO, "2.39-0ubuntu8.10+esm2", "CVE-2026-0002")]
    out = sbom.classify("glibc", "2.39-0ubuntu8.9", FREE, PRO, free, pro)
    assert out["CVE-2026-0001"]["class"] == "fixed-free"
    assert out["CVE-2026-0001"]["fixed"] == "2.39-0ubuntu8.10"
    assert out["CVE-2026-0002"]["class"] == "fixed-pro"
    assert out["CVE-2026-0003"]["class"] == "no-fix"


def test_fix_not_above_installed_is_ignored():
    r = rec("UBUNTU-CVE-9", FREE, "1.0-1", "CVE-2026-0009")
    assert sbom.fixed_for(r, "glibc", FREE, "1.0-1") is None
    assert sbom.fixed_for(r, "glibc", FREE, "1.0-0") == "1.0-1"
    assert sbom.fixed_for(r, "other", FREE, "1.0-0") is None
    assert sbom.fixed_for(r, "glibc", PRO, "1.0-0") is None


def test_cve_ids_from_usn_and_own_id():
    assert sbom.cve_ids({"id": "USN-1-1", "related": ["CVE-2026-1", "USN-2"]}) == ["CVE-2026-1"]
    assert sbom.cve_ids({"id": "UBUNTU-CVE-2026-5"}) == ["CVE-2026-5"]
    assert sbom.cve_ids({"id": "LSN-1"}) == ["LSN-1"]


def comps():
    return [{"name": "libc6", "version": "2.39-0ubuntu8.9", "arch": "amd64", "source": "glibc",
             "source_version": "2.39-0ubuntu8.9", "files": []},
            {"name": "ros-jazzy-tf2", "version": "0.36", "arch": "amd64", "source": "ros-jazzy-tf2",
             "source_version": "0.36", "files": []}]


def test_analyse_and_cyclonedx(tmp_path):
    kev_file = tmp_path / "kev.json"
    kev_file.write_text(json.dumps({"vulnerabilities": [{"cveID": "CVE-2026-0001"}]}))
    kev = sbom.load_kev(kev_file)
    assert kev == {"CVE-2026-0001"}
    records = {"A": rec("A", FREE, "2.39-0ubuntu8.10", "CVE-2026-0001"),
               "B": rec("B", PRO, "2.39-0ubuntu8.10+esm1", "CVE-2026-0002"),
               "C": rec("C", FREE, None, "CVE-2026-0003")}
    asked = []

    def ids_for(queries):
        asked.extend(queries)
        table = {FREE: {"A", "C"}, PRO: {"B"}}
        return [table[e] for _, _, e in queries]

    findings = sbom.analyse(comps(), "24.04", ids_for, records.__getitem__, kev)
    # ROS packages have no OSV feed and are not queried
    assert {q[0] for q in asked} == {"glibc"}
    assert {q[2] for q in asked} == {FREE, PRO}
    bom = sbom.build_bom("img", "/bin/n", "24.04", comps(), ["/ws/x.so"], findings, kev,
                         "2026-01-01T00:00:00Z")
    assert bom["bomFormat"] == "CycloneDX" and bom["specVersion"] == "1.5"
    assert [c["name"] for c in bom["components"]] == ["libc6", "ros-jazzy-tf2"]
    assert bom["components"][0]["purl"].startswith("pkg:deb/ubuntu/libc6@2.39-0ubuntu8.9")
    s = sbom.summarise(bom)
    assert (s["packages"], s["uncovered"], s["unowned"], s["cves"]) == (2, 1, 1, 3)
    assert (s["fixed-free"], s["fixed-pro"], s["no-fix"], s["kev"]) == (1, 1, 1, 1)
    assert s["kev_ids"] == ["CVE-2026-0001"]
    refs = {a["ref"] for v in bom["vulnerabilities"] for a in v["affects"]}
    assert refs == {bom["components"][0]["bom-ref"]}


def test_write_summary(tmp_path):
    bom = sbom.build_bom("img", "/bin/n", "24.04", comps(), [], {}, set(), "t")
    f = tmp_path / "a.json"
    f.write_text(json.dumps(bom))
    out = tmp_path / "s.md"
    sbom.write_summary(out, [("Test", str(f))])
    assert "| Test | 2 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |" in out.read_text()
