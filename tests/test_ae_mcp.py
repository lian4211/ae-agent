"""tests/test_ae_mcp.py —— MCP 工具离线测试（不启动 AE；仅调用不触碰 AfterFX 的工具）"""
import json
import os

import pytest

from conftest import ASSETS

ae_mcp = pytest.importorskip("ae_mcp")


def test_ae_ops_catalog_tools():
    r = json.loads(ae_mcp.ae_ops())
    assert r["total"] == 77 and r["count"] == 77
    r2 = json.loads(ae_mcp.ae_ops("R-"))
    assert r2["count"] == 10 and r2["ops"][0]["id"] == "R-01"
    r3 = json.loads(ae_mcp.ae_ops("2.5"))
    assert r3["count"] == 9


def test_ae_verify_tool():
    r = json.loads(ae_mcp.ae_verify(os.path.join(ASSETS, "clip.mp4"),
                                    {"width": 320, "height": 180, "fps": 30}))
    assert r["ok"] and r["video"]["width"] == 320
    bad = json.loads(ae_mcp.ae_verify(os.path.join(ASSETS, "clip.mp4"), {"width": 640}))
    assert not bad["ok"] and any("宽度不符" in p for p in bad["problems"])


def test_ae_text_outlines_and_auto_trace_tools():
    t = json.loads(ae_mcp.ae_text_outlines("AE", font="yahei-bold", size=64, x=40, y=130))
    assert t["num_contours"] == 3 and [c["mode"] for c in t["contours"]] == ["add", "subtract", "add"]
    a = json.loads(ae_mcp.ae_auto_trace(os.path.join(ASSETS, "shape_alpha.png")))
    assert a["num_contours"] == 4 and a["bbox"] == [46.0, 47.0, 250.0, 114.0]
    err = json.loads(ae_mcp.ae_text_outlines("AE", font="no_such_font_xyz"))
    assert err["ok"] is False and "找不到字体" in err["error"]


def test_ae_track_tool_point_and_errors():
    r = json.loads(ae_mcp.ae_track("point", os.path.join(ASSETS, "track_frames"),
                                   {"x": 50, "y": 90, "times": [0.0, 0.5, 0.9]}))
    assert r["ok"] and r["count"] == 3
    assert abs(r["data"][1]["x"] - 170) < 3
    assert r["summary"]["n"] == 3
    bad = json.loads(ae_mcp.ae_track("point", os.path.join(ASSETS, "no_such_dir"), {"x": 1, "y": 1}))
    assert bad["ok"] is False
    bad2 = json.loads(ae_mcp.ae_track("unknown", os.path.join(ASSETS, "track_frames"), {}))
    assert bad2["ok"] is False and "未知 kind" in bad2["error"]


def test_ae_track_tool_planar_and_stabilize():
    r = json.loads(ae_mcp.ae_track("planar", os.path.join(ASSETS, "planar_frames"),
                                   {"roi": [60, 30, 200, 120], "times": [0.0, 0.3, 0.6]}))
    assert r["ok"] and r["count"] == 3 and r["data"][0]["x"] == 160
    s = json.loads(ae_mcp.ae_track("stabilize", os.path.join(ASSETS, "shake_frames"),
                                   {"times": [0.0, 0.2]}))
    assert s["ok"] and s["count"] == 2 and s["data"][0]["dx"] == 0


def test_ae_run_ops_validation_does_not_launch_ae():
    r = json.loads(ae_mcp.ae_run_ops("nonexistent.aep", [{"params": {}}]))
    assert r["ok"] is False and "缺少 op 字段" in r["error"]
    r2 = json.loads(ae_mcp.ae_run_ops("nonexistent.aep", "not-a-list"))
    assert r2["ok"] is False
    info = json.loads(ae_mcp.ae_info(os.path.join(ASSETS, "no_such.aep")))
    assert info["ok"] is False and "工程不存在" in info["error"]
    ren = json.loads(ae_mcp.ae_render(os.path.join(ASSETS, "no_such.aep"), "c", "o.mp4"))
    assert ren["ok"] is False and "工程不存在" in ren["error"]
