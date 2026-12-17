"""tests/test_aetrack.py —— 跟踪/稳定/人脸/平面跟踪算法单测（OpenCV，不启动 AE）"""
import glob
import json
import math
import os

import pytest

import aetrack
from conftest import ASSETS


def _frames(name):
    return sorted(glob.glob(os.path.join(ASSETS, name, "*.png")))


def _truth(name):
    with open(os.path.join(ASSETS, name), encoding="utf-8") as f:
        return json.load(f)


# ------------------------------------------------------------------ R-05 点跟踪
def test_track_point_accuracy_and_fields():
    frames = _frames("track_frames")
    truth = _truth("track_truth.json")["frames"]
    data = aetrack.track_point(frames, 50, 90)
    assert len(data) == 30 == len(truth)
    assert data[0]["time"] == 0.0 and data[0]["x"] == 50 and data[0]["y"] == 90
    assert all(d["ok"] for d in data)
    err = max(math.hypot(d["x"] - t["x"], d["y"] - t["y"]) for d, t in zip(data, truth))
    assert err < 2.5, err
    assert data[-1]["x"] > 270 and all(0.9 <= d["score"] <= 1.0001 for d in data)


def test_track_point_times_subsampling_is_accurate():
    """times 抽帧：逐帧跟踪后抽样，稀疏时间点也保持精度（而非跳帧匹配）。"""
    frames = _frames("track_frames")
    truth = _truth("track_truth.json")["frames"]
    data = aetrack.track_point(frames, 50, 90, times=[0.0, 0.5, 0.9])
    assert [d["time"] for d in data] == [0.0, 0.5, 0.9]
    assert len(data) == 3
    for d, k in zip(data, [0, 15, 27]):
        assert abs(d["x"] - truth[k]["x"]) < 2.5
        assert abs(d["y"] - truth[k]["y"]) < 2.5


def test_track_point_times_clamped():
    frames = _frames("track_frames")
    data = aetrack.track_point(frames, 50, 90, times=[-0.5, 5.0])
    assert len(data) == 2
    assert data[0]["x"] == 50 and data[1]["x"] > 270


def test_track_flow_on_textured_plane():
    """LK 光流需要纹理特征：在带几何纹理的平面上误差 <2px。"""
    frames = _frames("planar_frames")
    truth = _truth("planar_truth.json")["frames"]
    data = aetrack.track_flow(frames, 160, 90, win=31)
    assert len(data) == 20
    assert all(d["ok"] for d in data)
    err = max(math.hypot(d["x"] - t["x"], d["y"] - t["y"]) for d, t in zip(data, truth))
    assert err < 2.0, err


def test_track_flow_times_subset():
    frames = _frames("planar_frames")
    data = aetrack.track_flow(frames, 160, 90, win=31, times=[0.0, 0.3, 0.6])
    assert len(data) == 3 and data[0]["x"] == 160
    assert data[1]["x"] > 172 and data[2]["x"] > 190


# ------------------------------------------------------------------ R-07 稳定
def test_stabilize_matches_truth():
    frames = _frames("shake_frames")
    truth = _truth("shake_truth.json")["frames"]
    data = aetrack.stabilize(frames)
    assert len(data) == 24 == len(truth)
    assert data[0]["dx"] == 0 and data[0]["rotation"] == 0 and data[0]["scale"] == 1.0
    assert max(abs(d["dx"] - t["dx"]) for d, t in zip(data, truth)) < 1.0
    assert max(abs(d["dy"] - t["dy"]) for d, t in zip(data, truth)) < 1.0
    assert max(abs(d["rotation"] - t["rotation"]) for d, t in zip(data, truth)) < 0.15
    assert max(abs(d["scale"] - t["scale"]) for d, t in zip(data, truth)) < 0.004
    assert all(d["inliers"] > 30 for d in data[1:])      # 第 0 帧为参考帧，无内点估计


def test_stabilize_smooth_and_times():
    frames = _frames("shake_frames")
    raw = aetrack.stabilize(frames)
    sm = aetrack.stabilize(frames, smooth=2)
    assert len(sm) == len(raw)
    assert sm[0]["dx"] != raw[0]["dx"]          # 平滑后首帧也受邻域影响
    sub = aetrack.stabilize(frames, smooth=2, times=[0.0, 0.3, 0.6])
    assert [d["time"] for d in sub] == [0.0, 0.3, 0.6]
    assert len(sub) == 3


def test_stabilize_correction_sign_and_clamp():
    motion = [{"time": 0.0, "dx": 0.0, "dy": 0.0, "rotation": 0.0, "scale": 1.0},
              {"time": 0.1, "dx": 5.0, "dy": -3.0, "rotation": 2.0, "scale": 1.02},
              {"time": 0.2, "dx": 0.0, "dy": 0.0, "rotation": 0.0, "scale": 0.2}]
    corr = aetrack.stabilize_correction(motion, center=[200, 130])
    assert corr[0]["x"] == 200 and corr[0]["y"] == 130 and corr[0]["rotation"] == 0
    assert corr[1]["x"] == 195 and corr[1]["y"] == 133
    assert corr[1]["rotation"] == -2.0
    assert corr[1]["scale"] == pytest.approx(1.0 / 1.02, abs=1e-4)
    # scale 低于 0.5 被 clamp：base/0.5 = 2.0
    assert corr[2]["scale"] == pytest.approx(2.0, abs=1e-6)
    # width/height 推导中心
    c2 = aetrack.stabilize_correction(motion, width=400, height=260)
    assert c2[1]["x"] == 195 and c2[1]["y"] == 133
    with pytest.raises(ValueError):
        aetrack.stabilize_correction(motion)
    # 可关闭旋转/缩放
    c3 = aetrack.stabilize_correction(motion, center=[100, 100], apply_rotation=False, apply_scale=False)
    assert "rotation" not in c3[1] and "scale" not in c3[1]


# ------------------------------------------------------------------ R-08 蒙版跟踪
def test_mask_track_accuracy():
    frames = _frames("track_frames")
    truth = _truth("track_truth.json")["frames"]
    data = aetrack.mask_track(frames, 50, 90, 28, 28)
    assert len(data) == 30
    assert all(d["ok"] for d in data)
    err = max(math.hypot(d["dx"] - (t["x"] - 50), d["dy"] - (t["y"] - 90))
              for d, t in zip(data, truth))
    assert err < 2.5, err


def test_mask_track_times_subset():
    frames = _frames("track_frames")
    data = aetrack.mask_track(frames, 50, 90, 28, 28, times=[0.0, 0.5])
    assert len(data) == 2 and data[0]["dx"] == 0 and data[1]["dx"] > 115


# ------------------------------------------------------------------ R-09 人脸跟踪
def test_detect_faces_matches_truth():
    frames = _frames("face_frames")
    info = _truth("face_truth.json")
    base = info["base"]
    data = aetrack.detect_faces(frames)
    assert len(data) == 20
    assert all(d["detected"] for d in data)
    for d, t in zip(data, info["frames"]):
        assert abs(d["cx"] - (base["cx"] + t["dx"])) < 4.0
        assert abs(d["cy"] - (base["cy"] + t["dy"])) < 4.0
        assert d["faces"] >= 1 and d["width"] > 15 and d["height"] > 15
    assert data[-1]["cx"] - data[0]["cx"] == pytest.approx(76, abs=4)


def test_detect_faces_times_and_summary():
    frames = _frames("face_frames")
    sub = aetrack.detect_faces(frames, times=[0.0, 0.3, 0.6])
    assert len(sub) == 3 and all(d["detected"] for d in sub)
    s = aetrack.summarize(sub, keys=("cx", "cy"))
    assert s["n"] == 3 and s["failed"] == 0
    assert s["cx"]["span"] > 60


# ------------------------------------------------------------------ R-10 平面跟踪
def test_planar_track_matches_truth():
    frames = _frames("planar_frames")
    info = _truth("planar_truth.json")
    data = aetrack.planar_track(frames, roi=info["roi"])
    assert len(data) == 20
    assert all(d["ok"] and d["matches"] >= 8 for d in data)
    xy = max(math.hypot(d["x"] - t["x"], d["y"] - t["y"]) for d, t in zip(data, info["frames"]))
    rot = max(abs(d["rotation"] - t["rotation"]) for d, t in zip(data, info["frames"]))
    sc = max(abs(d["scale"] - t["scale"]) for d, t in zip(data, info["frames"]))
    assert xy < 2.0, xy
    assert rot < 1.5, rot
    assert sc < 0.02, sc


def test_planar_track_times_and_summarize():
    frames = _frames("planar_frames")
    data = aetrack.planar_track(frames, roi=[60, 30, 200, 120], times=[0.0, 0.3, 0.6])
    assert [d["time"] for d in data] == [0.0, 0.3, 0.6]
    assert data[0]["x"] == 160 and data[2]["x"] > 190
    full = aetrack.planar_track(frames, roi=[60, 30, 200, 120])
    s = aetrack.summarize(full)
    assert s["n"] == 20 and s["failed"] == 0
    for k in ("x", "y", "rotation", "scale"):
        assert set(s[k]) == {"min", "max", "mean", "span", "max_step"}
    assert s["x"]["min"] == 160 and s["x"]["span"] > 30
