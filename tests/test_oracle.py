from __future__ import annotations

import json

from conftest import IFACE_ROS1, IFACE_ROS2, make_run

from lazarus.oracle import main, normalise_interface, run_case


def judge(root, cand="ros2"):
    return run_case("c", root / "runs", root / "reports", cand)


def test_identical_runs_pass(case):
    make_run(case / "runs/c/ros2_0", "ros2", noise=0.001, seed=1)
    r = judge(case)
    assert r["verdict"] == "PASS", r["ok"]
    for ext in ("md", "json", "png"):
        assert (case / "reports" / f"c.{ext}").stat().st_size > 0
    assert json.loads((case / "reports/c.json").read_text())["verdict"] == "PASS"


def test_shift_of_0p1m_fails(case):
    make_run(case / "runs/c/ros2_0", "ros2", dx=0.1, noise=0.001, seed=1)
    r = judge(case)
    assert r["verdict"] == "FAIL"
    assert not r["ok"]["ate_rms"] and not r["ok"]["ate_max"]
    assert r["ok"]["geometry"] and r["ok"]["occ_disagree"]
    assert abs(r["worst"]["ate_rms"] - 0.1) < 0.01


def test_shifted_stamps_pose_fails_map_still_valid(case):
    make_run(case / "runs/c/ros2_0", "ros2", stamp_off=1_000_000, seed=1)
    r = judge(case)
    assert r["verdict"] == "FAIL"
    assert not r["ok"]["unmatched"]
    assert r["worst"]["unmatched"] == 1.0
    # map family is not blanked and still passes
    for k in ("geometry", "occ_disagree", "known_disagree"):
        assert r["worst"][k] == 0.0 and r["ok"][k]
    # NaN pose metrics are serialised as null
    assert json.loads((case / "reports/c.json").read_text())["worst"]["ate_rms"] is None


def test_moved_origin_geometry_fails_ate_zero(case):
    make_run(case / "runs/c/ros2_0", "ros2", origin_dx=0.5, noise=0.001, seed=1)
    r = judge(case)
    assert r["verdict"] == "FAIL"
    assert not r["ok"]["geometry"] and r["worst"]["geometry"] == 1.0
    assert r["ok"]["ate_rms"]
    same = [p for p in r["pairs"] if p["ref"] == "ros1_0"][0]
    assert same["ate_rms"] == 0.0


def test_chaotic_band_inconclusive(tmp_path):
    root = tmp_path / "runs" / "c"
    make_run(root / "ros1_0", "ros1", dx=0.0)
    make_run(root / "ros1_1", "ros1", dx=1.0)  # 1 m = 20 cells > 10
    make_run(root / "ros2_0", "ros2", dx=0.0)
    r = judge(tmp_path)
    assert r["verdict"] == "INCONCLUSIVE"


def test_interface_mismatch_fails(case):
    bad = IFACE_ROS2.replace("    /map: nav_msgs/msg/OccupancyGrid\n", "")
    make_run(case / "runs/c/ros2_0", "ros2", noise=0.001, seed=1, iface=bad)
    r = judge(case)
    assert r["verdict"] == "FAIL" and not r["interface_ok"]
    assert all(r["ok"].values())


def test_cand_prefix_and_exit_code(case, capsys):
    make_run(case / "runs/c/mut_0", "ros2", dx=0.1, noise=0.001, seed=1)
    rc = main(["c", "--runs", str(case / "runs"),
               "--reports", str(case / "reports"), "--cand", "mut"])
    assert rc == 1 and "FAIL" in capsys.readouterr().out


def test_missing_runs_is_error(case, capsys):
    rc = main(["c", "--runs", str(case / "runs"),
               "--reports", str(case / "reports")])
    assert rc == 3


def test_normaliser():
    a = normalise_interface(IFACE_ROS1)
    b = normalise_interface(IFACE_ROS2)
    assert a == b
    assert "pub /map nav_msgs/OccupancyGrid" in a
    assert "sub /scan sensor_msgs/LaserScan" in a
    assert not any("rosout" in x or "parameter_events" in x or "logger" in x
                   or "parameters" in x for x in a)
    assert not any("/msg/" in x for x in b)
