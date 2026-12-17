"""tests/test_ae_api.py —— Python 声明式 API 离线单测（mock 桥接，不启动 AE）"""
import os

import pytest

import ae
import aebridge


class FakeBridge:
    """替换 aebridge.run_task：记录任务并按 op 返回成功结果。"""

    def __init__(self, fail_ops=None, task_error=None):
        self.calls = []
        self.fail_ops = set(fail_ops or [])
        self.task_error = task_error

    def __call__(self, task, timeout=240, work_dir=None, keep=False, exe=None):
        self.calls.append(task)
        results = []
        for item in task.get("ops", []):
            op = item["op"]
            if op in self.fail_ops:
                results.append({"op": op, "ok": False, "error": "模拟失败: %s" % op, "line": 42})
            else:
                results.append({"op": op, "ok": True, "data": {"op": op, "params": item["params"]}, "ms": 3})
        out = {"ok": self.task_error is None, "results": results, "saved": task.get("save"),
               "_elapsed": 0.01, "_exit": 0, "_work_dir": "mock"}
        if self.task_error:
            out["error"] = self.task_error
        return out


@pytest.fixture
def bridge(monkeypatch):
    def _make(**kw):
        fb = FakeBridge(**kw)
        monkeypatch.setattr(aebridge, "run_task", fb)
        return fb
    return _make


def test_task_open_existing_project(tmp_path, bridge):
    fb = bridge()
    proj = tmp_path / "p.aep"
    proj.write_bytes(b"x")
    a = ae.AE(project=str(proj))
    a.new_comp("main", width=320, height=180, duration=1)
    task = fb.calls[0]
    assert task["open"] == str(proj)
    assert "new" not in task
    assert task["save"] == str(proj)
    assert task["ops"][0]["op"] == "C-01"
    assert task["ops"][0]["params"]["width"] == 320


def test_task_new_when_project_missing(tmp_path, bridge):
    fb = bridge()
    a = ae.AE(project=str(tmp_path / "new.aep"))
    a.new_comp("main")
    task = fb.calls[0]
    assert task.get("new") is True and "open" not in task
    assert task["save"].endswith("new.aep")


def test_new_project_never_reuses_old_project(tmp_path, bridge):
    fb = bridge()
    proj = tmp_path / "old.aep"
    proj.write_bytes(b"x")
    a = ae.AE(project=str(proj))
    a.new_project(path=str(tmp_path / "fresh.aep"))
    task = fb.calls[0]
    assert task["ops"][0]["op"] == "P-01"
    assert task["ops"][0]["params"]["action"] == "new"
    assert task.get("new") is True and "open" not in task
    assert a.project.endswith("fresh.aep")
    assert task["save"].endswith("fresh.aep")


def test_batch_queues_until_exit_and_preserves_order(tmp_path, bridge):
    fb = bridge()
    a = ae.AE(project=str(tmp_path / "b.aep"))
    with a.batch() as b:
        assert b.add_keyframe("c", "l", "position", 0, [0, 0]) is None
        b.add_keyframe("c", "l", "position", 1, [100, 0], mode="easy_ease")
        b.motion_blur("c", layer="l")
        assert len(fb.calls) == 0          # 尚未执行
    assert len(fb.calls) == 1              # 退出 with 一次性提交
    ops = fb.calls[0]["ops"]
    assert [o["op"] for o in ops] == ["K-01", "K-01", "K-09"]
    assert ops[1]["params"]["mode"] == "easy_ease"
    assert len(a.history) == 3 and all(h["ok"] for h in a.history)
    assert [r["ok"] for r in a.last_results] == [True, True, True]


def test_batch_exception_in_with_does_not_execute(tmp_path, bridge):
    fb = bridge()
    a = ae.AE(project=str(tmp_path / "c.aep"))
    with pytest.raises(ValueError):
        with a.batch():
            a.add_keyframe("c", "l", "position", 0, [0, 0])
            raise ValueError("boom")
    assert fb.calls == []
    assert a._queue is None


def test_op_error_raised_with_op_and_message(tmp_path, bridge):
    bridge(fail_ops={"C-01"})
    a = ae.AE(project=str(tmp_path / "d.aep"))
    with pytest.raises(ae.OpError) as ei:
        a.new_comp("main")
    assert ei.value.op == "C-01"
    assert "模拟失败" in str(ei.value)
    assert ei.value.result["line"] == 42


def test_raise_on_error_false_returns_error_dict(tmp_path, bridge):
    bridge(fail_ops={"V-01"})
    a = ae.AE(project=str(tmp_path / "e.aep"), raise_on_error=False)
    r = a.add_effect("c", "l", "ADBE Gaussian Blur 2")
    assert r["ok"] is False and r["op"] == "V-01" and "模拟失败" in r["error"]


def test_batch_failure_raises_after_all_ops_reported(tmp_path, bridge):
    bridge(fail_ops={"K-09"})
    a = ae.AE(project=str(tmp_path / "f.aep"))
    with pytest.raises(ae.OpError):
        with a.batch():
            a.add_keyframe("c", "l", "position", 0, [0, 0])
            a.motion_blur("c", layer="l")
    assert len(a.last_results) == 2
    assert a.last_results[0]["ok"] and not a.last_results[1]["ok"]


def test_task_level_failure_without_results_raises_aeerror(tmp_path, bridge):
    bridge(task_error="保存失败")
    a = ae.AE(project=str(tmp_path / "g.aep"))
    with pytest.raises(ae.AEError):
        a.info()
    # 有 results 时任务级失败以 TASK 伪 op 追加并抛 OpError
    class B2(FakeBridge):
        def __call__(self, task, **kw):
            return {"ok": False, "error": "保存失败", "results": [{"op": "C-01", "ok": True, "data": {}}]}
    import aebridge as ab
    aebridge.run_task = B2()
    with pytest.raises(ae.OpError) as ei:
        a.info()
    assert ei.value.op == "TASK"


def test_auto_save_false_omits_save(tmp_path, bridge):
    fb = bridge()
    a = ae.AE(project=str(tmp_path / "h.aep"), auto_save=False)
    a.new_comp("main")
    assert "save" not in fb.calls[0]


def test_params_keep_explicit_none(tmp_path, bridge):
    fb = bridge()
    a = ae.AE(project=str(tmp_path / "i.aep"))
    a.parent_layer("c", "child", None)        # 解除父子关系
    assert "parent" in fb.calls[0]["ops"][0]["params"]
    assert fb.calls[0]["ops"][0]["params"]["parent"] is None


def test_mask_from_text_builds_contours(tmp_path, bridge):
    fb = bridge()
    a = ae.AE(project=str(tmp_path / "j.aep"))
    res = a.mask_from_text("Comp", "AE", font="yahei-bold", size=64, x=40, y=130,
                           name="字形轮廓层")
    op = fb.calls[0]["ops"][0]
    assert op["op"] == "M-07"
    p = op["params"]
    assert p["comp"] == "Comp" and p["layer"] is None and p["name"] == "字形轮廓层"
    assert len(p["contours"]) >= 2
    assert all("points" in c and "mode" in c for c in p["contours"])
    assert res["outlines"]["num_contours"] == len(p["contours"])
    assert res["outlines"]["num_points"] > 0
    assert res["outlines"]["bbox"][2] > 0


def test_mask_from_image_builds_contours(tmp_path, bridge):
    fb = bridge()
    a = ae.AE(project=str(tmp_path / "k.aep"))
    img = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "shape_alpha.png")
    res = a.mask_from_image("Comp", "Shape", img, replace_existing=True)
    op = fb.calls[0]["ops"][0]
    assert op["op"] == "M-08"
    assert op["params"]["layer"] == "Shape" and op["params"]["replace_existing"] is True
    assert len(op["params"]["contours"]) >= 1
    assert res["trace"]["num_contours"] == len(op["params"]["contours"])
    assert res["trace"]["area_ratio"] > 0


def test_keylight_setup_passes_color_key_params(tmp_path, bridge):
    fb = bridge()
    a = ae.AE(project=str(tmp_path / "kl.aep"))
    a.keylight_setup("c", "l", screen_color="#14B140", tolerance=42, keylight=True)
    p = fb.calls[0]["ops"][0]["params"]
    assert p["screen_color"] == "#14B140" and p["tolerance"] == 42 and p["keylight"] is True
    assert p["fallback"] is None          # 运行时 runOp 会过滤 null 参数


def test_track_point_module_wrapper():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    frames = sorted(os.path.join(root, "assets", "track_frames", f)
                    for f in os.listdir(os.path.join(root, "assets", "track_frames")))
    data = ae.track_point(frames, 50, 90)
    assert len(data) == 30 and data[0]["x"] == pytest.approx(50, abs=1.0)
    assert data[-1]["x"] > 250 and all(d["ok"] for d in data)


def test_op_error_str_contains_op_id():
    e = ae.OpError("K-01", {"error": "canVaryOverTime 为 false"})
    assert str(e) == "[K-01] canVaryOverTime 为 false"
    assert isinstance(e, ae.AEError)
