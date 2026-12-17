"""tests/test_aemask.py —— 文字轮廓 / 自动追踪生成蒙版轮廓（fontTools + OpenCV，不启动 AE）"""
import os

import pytest

import aemask
from conftest import ASSETS


def test_resolve_font_aliases_and_error():
    p = aemask.resolve_font("yahei")
    assert os.path.exists(p) and p.lower().endswith((".ttc", ".ttf"))
    pb = aemask.resolve_font("yahei-bold")
    assert os.path.exists(pb) and pb != p
    assert aemask.resolve_font(pb) == pb            # 直接传字体文件路径
    with pytest.raises(FileNotFoundError):
        aemask.resolve_font("definitely_no_such_font_xyz")


def test_simplify_points_reduces_collinear():
    pts = [[0, 0], [1, 0], [2, 0], [3, 0], [4, 0], [4, 4], [0, 4]]
    out = aemask.simplify_points(pts, epsilon=1.0)
    assert isinstance(out, list) and len(out) == 4
    assert [0, 0] in out and [4, 4] in out


def test_text_outlines_structure_and_modes():
    o = aemask.text_outlines("AE", font="yahei-bold", size=64, x=40, y=130)
    assert o["num_contours"] == len(o["contours"]) == 3      # A 外轮廓 + A 内孔 + E
    assert o["num_points"] == sum(len(c["points"]) for c in o["contours"])
    assert [c["mode"] for c in o["contours"]] == ["add", "subtract", "add"]
    for c in o["contours"]:
        assert c["closed"] is True and len(c["points"]) >= 3
        assert all(len(p) == 2 for p in c["points"])
    x, y, w, h = o["bbox"]
    assert x >= 38 and y >= 80 and 70 < w < 95 and 40 < h < 56
    assert os.path.exists(o["font_path"])


def test_text_outlines_align_tracking_and_size():
    left = aemask.text_outlines("AE", font="yahei-bold", size=64, x=40, y=130, align="left")
    center = aemask.text_outlines("AE", font="yahei-bold", size=64, x=40, y=130, align="center")
    right = aemask.text_outlines("AE", font="yahei-bold", size=64, x=40, y=130, align="right")
    assert left["bbox"][0] == pytest.approx(40, abs=1)
    assert center["bbox"][0] < 0 and abs(center["bbox"][0] + center["bbox"][2] / 2 - 40) < 1.5
    assert right["bbox"][0] + right["bbox"][2] == pytest.approx(40, abs=3)

    t0 = aemask.text_outlines("AE", font="yahei-bold", size=64, x=40, y=130, tracking=0)
    t200 = aemask.text_outlines("AE", font="yahei-bold", size=64, x=40, y=130, tracking=200)
    assert t200["bbox"][2] > t0["bbox"][2] + 5

    big = aemask.text_outlines("AE", font="yahei-bold", size=128, x=40, y=260)
    assert big["bbox"][2] == pytest.approx(left["bbox"][2] * 2, abs=2)
    assert big["bbox"][3] == pytest.approx(left["bbox"][3] * 2, abs=2)


def test_text_outlines_multiline_and_epsilon():
    o = aemask.text_outlines("A\nB", font="yahei-bold", size=64, x=40, y=130, lines=["A", "B"])
    assert o["num_contours"] == 5                     # A(2) + B(2) 轮廓…含内孔
    assert len(o["lines"]) == 2
    assert o["lines"][1]["baseline"] > o["lines"][0]["baseline"]
    assert o["bbox"][3] > 100

    t0 = aemask.text_outlines("AE", font="yahei-bold", size=160, x=40, y=260, epsilon=0.3)
    t3 = aemask.text_outlines("AE", font="yahei-bold", size=160, x=40, y=260, epsilon=3.0)
    assert t3["num_points"] < t0["num_points"]
    assert t3["num_contours"] == t0["num_contours"]


def test_auto_trace_alpha_shape():
    t = aemask.auto_trace(os.path.join(ASSETS, "shape_alpha.png"))
    assert t["num_contours"] == 4
    assert t["num_points"] == sum(len(c["points"]) for c in t["contours"])
    assert [c["mode"] for c in t["contours"]] == ["add", "add", "add", "subtract"]
    assert t["bbox"] == [46.0, 47.0, 250.0, 114.0]
    assert t["area_ratio"] == pytest.approx(0.1685, abs=0.01)
    assert all(c["closed"] for c in t["contours"])


def test_auto_trace_min_area_and_epsilon():
    base = aemask.auto_trace(os.path.join(ASSETS, "shape_alpha.png"), min_area=40)
    coarse = aemask.auto_trace(os.path.join(ASSETS, "shape_alpha.png"), min_area=2000)
    assert coarse["num_contours"] == 3 < base["num_contours"]
    # min_area 作用于外轮廓（add）；孔洞（subtract）按 min_area*0.2 保留
    outer = [a for c, a in zip(coarse["contours"], coarse["areas"]) if c["mode"] == "add"]
    holes = [a for c, a in zip(coarse["contours"], coarse["areas"]) if c["mode"] == "subtract"]
    assert all(a >= 2000 for a in outer) and all(a >= 400 for a in holes)

    t0 = aemask.auto_trace(os.path.join(ASSETS, "shape_alpha.png"), epsilon=0.8)
    t3 = aemask.auto_trace(os.path.join(ASSETS, "shape_alpha.png"), epsilon=3.0)
    assert t3["num_points"] < t0["num_points"]
    with pytest.raises(ValueError):
        aemask.auto_trace(os.path.join(ASSETS, "shape_alpha.png"), min_area=100000)


def test_auto_trace_scale_offset_and_luma():
    t = aemask.auto_trace(os.path.join(ASSETS, "shape_alpha.png"), x=100, y=50, scale=0.5)
    assert t["bbox"] == [123.0, 73.5, 125.0, 57.0]
    assert t["num_contours"] == 4

    blob = aemask.auto_trace(os.path.join(ASSETS, "blob.png"), mode="luma")
    assert blob["num_contours"] == 2
    assert [c["mode"] for c in blob["contours"]] == ["add", "add"]
    assert blob["area_ratio"] > 0.1
    blob2 = aemask.auto_trace(os.path.join(ASSETS, "blob.png"), mode="luma", threshold=100)
    assert blob2["num_contours"] == 2
    inv = aemask.auto_trace(os.path.join(ASSETS, "blob.png"), mode="luma", invert=True)
    assert inv["bbox"][2] == 319.0 and inv["num_contours"] == 3
