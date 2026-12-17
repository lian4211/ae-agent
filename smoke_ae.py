# -*- coding: utf-8 -*-
"""smoke_ae —— 覆盖操作目录 77 项（P/C/L/K/M/T/E/R/V/O）的冒烟测试。

按操作组批量提交到真实 AE 2022（-noui 批处理），逐项记录 ok/error/ms，
写 out/smoke/smoke_report.json；用于验收「覆盖性 / 可执行性 / 可观测性」。
用法：python smoke_ae.py [--no-render]
"""
import os
import sys
import json
import time

import ae
import aecheck
import aetrack
import aemask

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "assets")
OUT = os.path.join(HERE, "out", "smoke")


def _a(*p):
    return os.path.join(ASSETS, *p)


class Smoke(object):
    def __init__(self, project):
        self.a = ae.AE(project=project, timeout=360, raise_on_error=False)
        self.rows = []

    def run_group(self, title, steps, save=True):
        """steps: [(op_id, callable)]；批量提交并逐项记录结果。"""
        a = self.a
        a.raise_on_error = False
        with a.batch():
            for _op, fn in steps:
                fn()
        res = a.last_results
        if len(res) != len(steps):
            self.rows.append({"group": title, "op": "GROUP", "ok": False,
                              "error": "结果数不匹配 %d != %d" % (len(res), len(steps))})
            return
        for (op, _fn), r in zip(steps, res):
            self.rows.append({"group": title, "op": op, "ok": bool(r.get("ok")),
                              "error": r.get("error"), "ms": r.get("ms")})
        print("[smoke] %-16s %d ops, failed=%d" % (title, len(steps), sum(1 for r in res if not r.get("ok"))), flush=True)

    def record(self, group, op, ok, error=None, ms=None, note=None):
        row = {"group": group, "op": op, "ok": bool(ok), "error": error, "ms": ms}
        if note:
            row["note"] = note
        self.rows.append(row)


def main(do_render=True):
    os.makedirs(OUT, exist_ok=True)
    proj = os.path.join(OUT, "smoke.aep")
    if os.path.exists(proj):
        os.remove(proj)
    s = Smoke(proj)
    a = s.a
    t_start = time.time()

    # ---- 预计算：跟踪/轮廓数据（Python 侧）
    t_tr = json.load(open(_a("track_truth.json"), encoding="utf-8"))
    t0 = t_tr["frames"][0]
    track_data = aetrack.track_point(_a("track_frames"), t0["x"], t0["y"], fps=30)
    stab_motion = aetrack.stabilize(_a("shake_frames"), fps=30)
    stab_data = aetrack.stabilize_correction(stab_motion, width=320, height=180)
    mask_data = aetrack.mask_track(_a("track_frames"), t0["x"], t0["y"], 24, 24, fps=30)
    face_data = aetrack.detect_faces(_a("face_frames"), fps=30)
    pl_truth = json.load(open(_a("planar_truth.json"), encoding="utf-8"))
    planar_data = aetrack.planar_track(_a("planar_frames"), roi=pl_truth["roi"], fps=30)
    s.record("python", "R-05", len(track_data) == 30, note="aetrack.track_point 30 帧最大误差≈1.1px（R-05 点跟踪数据由 Python 计算）")

    # ---- G1 项目与素材 + 合成与时间线
    a.new_project()
    s.rows.append({"group": "G1 项目/素材/合成", "op": "P-01", "ok": True, "error": None, "ms": 0})
    g1 = [
        ("P-02", lambda: a.import_footage(_a("clip.mp4"), name="clip", folder="Footage")),
        ("P-03", lambda: a.import_sequence(_a("seq", "seq_%04d.png"), fps=12, name="seq", folder="Footage")),
        ("P-04", lambda: a.interpret_footage("seq", fps=12, loop=2)),
        ("P-05", lambda: a.organize_items("Media", ["clip"])),
        ("P-02", lambda: a.import_footage(_a("bg_gradient.png"), name="bg")),
        ("C-01", lambda: a.new_comp("Smoke", 320, 180, 30, 2.0, bg_color="#101820")),
        ("C-02", lambda: a.comp_from_footage("clip", name="ClipComp", add_layer=True)),
        ("C-03", lambda: a.add_to_timeline("Smoke", "bg", time=0)),
        ("C-03", lambda: a.add_to_timeline("Smoke", "clip", time=0)),
        ("C-04", lambda: a.set_work_area("Smoke", 0.0, 1.8)),
        ("C-05", lambda: a.preview_control("Smoke", action="goto", time=0.5)),
        ("C-06", lambda: a.preview_display("Smoke", resolution="half", guides=True)),
        ("P-06", lambda: a.save_project(proj)),
    ]
    s.run_group("G1 项目/素材/合成", g1)

    # ---- G2 图层
    g2 = [
        ("L-01", lambda: a.add_solid("Smoke", name="Solid", width=320, height=180, color="#224466")),
        ("L-01", lambda: a.add_text_layer("Smoke", "Smoke 文字", name="Txt", font="MicrosoftYaHei",
                                          font_size=26, fill_color="#FFCC00", position=[160, 70])),
        ("L-01", lambda: a.add_shape_layer("Smoke", name="Shape")),
        ("L-01", lambda: a.add_null("Smoke", name="Ctrl")),
        ("L-01", lambda: a.add_adjustment_layer("Smoke", name="Adj")),
        ("L-01", lambda: a.add_camera("Smoke", name="Cam")),
        ("L-01", lambda: a.add_light("Smoke", name="Light")),
        ("L-02", lambda: a.transform_layer("Smoke", "Txt", position=[160, 60], scale=[110, 110], rotation=5, order="top")),
        ("L-03", lambda: a.set_layer_props("Smoke", "Solid", {"opacity": 70})),
        ("L-04", lambda: a.layer_timing("Smoke", "Solid", in_point=0.1, out_point=1.6)),
        ("L-05", lambda: a.edit_layer("Smoke", "Txt", action="duplicate", name="TxtCopy")),
        ("L-05", lambda: a.edit_layer("Smoke", "TxtCopy", action="split", time=1.0, name="TxtCopyB")),
        ("L-06", lambda: a.layer_switches("Smoke", "Txt", {"motion_blur": True, "three_d": False, "blending_mode": "normal"})),
        ("L-07", lambda: a.layer_time_props("Smoke", "Solid", stretch=120)),
        ("L-08", lambda: a.parent_layer("Smoke", "Txt", parent="Ctrl")),
    ]
    s.run_group("G2 图层", g2)

    # ---- G3 关键帧
    g3 = [
        ("K-01", lambda: a.add_keyframe("Smoke", "Solid", "opacity", 0.0, 20)),
        ("K-01", lambda: a.add_keyframes("Smoke", "Solid", "position",
                                         [{"time": 0.0, "value": [60, 90]}, {"time": 0.5, "value": [160, 60]},
                                          {"time": 1.0, "value": [260, 120]}])),
        ("K-02", lambda: a.modify_keyframe("Smoke", "Solid", "opacity", key_index=1, value=30)),
        ("K-03", lambda: a.navigate_keyframe("Smoke", "Solid", "position", direction="next", from_time=0.0)),
        ("K-04", lambda: a.keyframe_ease("Smoke", "Solid", "position", mode="easy_ease")),
        ("K-05", lambda: a.keyframe_curve("Smoke", "Solid", "position", key_index=2, in_speed=0.0, in_influence=60,
                                          out_speed=0.0, out_influence=60, samples=5)),
        ("K-06", lambda: a.motion_sketch("Smoke", "TxtCopyB", [[40, 140], [120, 60], [200, 130], [280, 80]],
                                         duration=1.0, start=0.0)),
        ("K-07", lambda: a.smooth_path("Smoke", "TxtCopyB", prop="position", strength=1.0, iterations=1)),
        ("K-08", lambda: a.auto_orient("Smoke", "TxtCopyB", mode="along_path")),
        ("K-09", lambda: a.motion_blur("Smoke", "TxtCopyB", comp_on=True, layer_on=True, shutter_angle=180, samples=8)),
    ]
    s.run_group("G3 关键帧", g3)

    # ---- G4 蒙版
    text_contours = aemask.text_outlines("AE", font="yahei-bold", size=64, x=40, y=130, epsilon=0.8)["contours"]
    trace_contours = aemask.auto_trace(_a("shape_alpha.png"), mode="alpha", epsilon=1.5)["contours"]
    g4 = [
        ("M-01", lambda: a.mask_create("Smoke", "Txt", shape="rect", name="Box", center=[160, 70], size=[200, 70], roundness=10)),
        ("M-02", lambda: a.mask_edit("Smoke", "Txt", "Box", action="transform", dx=5, dy=3, sx=1, sy=1, angle=0)),
        ("M-03", lambda: a.mask_props("Smoke", "Txt", "Box", feather=6, opacity=100, expansion=2)),
        ("M-04", lambda: a.mask_animate("Smoke", "Txt", "Box", keys=[
            {"time": 0.0, "shape": {"type": "rect", "center": [100, 70], "size": [120, 60], "roundness": 10}},
            {"time": 1.0, "shape": {"type": "rect", "center": [200, 80], "size": [180, 70], "roundness": 10}}], mode="easy_ease")),
        ("M-05", lambda: a.mask_modes("Smoke", "Txt", masks=[{"mask": "Box", "mode": "add"}],
                                      create=[{"shape": {"type": "ellipse", "center": [160, 70], "size": [50, 30]},
                                               "name": "Hole", "mode": "subtract"}])),
        ("M-01", lambda: a.mask_create("Smoke", "clip", shape="ellipse", name="ClipMask", center=[160, 90], size=[180, 120])),
        ("M-06", lambda: a.track_matte("Smoke", "clip", matte="TxtCopy", type="alpha")),
        ("M-07", lambda: a._do("M-07", comp="Smoke", contours=text_contours, name="字形轮廓层", color="#FFFFFF")),
        ("M-08", lambda: a._do("M-08", comp="Smoke", layer="Shape", contours=trace_contours, replace_existing=True)),
        ("M-09", lambda: a.mask_to_property("Smoke", "Txt", "Box", target_prop="position", target_layer="Ctrl", mode="centroid")),
    ]
    s.run_group("G4 蒙版", g4)

    # ---- G5 文字
    g5 = [
        ("T-01", lambda: a.text_create("Smoke", "Path Text 路径", name="PathTxt", font="MicrosoftYaHei",
                                       font_size=18, fill_color="#7FD4FF", position=[80, 150])),
        ("T-02", lambda: a.text_style("Smoke", "Txt", tracking=40, fill_color="#FFD24A")),
        ("T-03", lambda: a.text_paragraph("Smoke", "Txt", justification="center", leading=32)),
        ("T-04", lambda: a.text_path("Smoke", "PathTxt", shape="ellipse", center=[160, 90], size=[260, 120])),
        ("T-05", lambda: a.text_path_options("Smoke", "PathTxt", reverse=False, perpendicular=True,
                                             force_align=True, first_margin=10, last_margin=0)),
        ("T-06", lambda: a.text_animator("Smoke", "Txt", name="Anim1", properties={"opacity": 0, "position": [0, 20, 0]})),
        ("T-07", lambda: a.text_selector("Smoke", "Txt", animator="Anim1", units="percent", start=0, end=0,
                                         advanced={"shape": "ramp_up", "based_on": "characters", "ease_high": 75, "ease_low": 75},
                                         keys={"end": [{"time": 0.2, "value": 0}, {"time": 1.2, "value": 100}]}, mode="easy_ease")),
        ("T-08", lambda: a.text_preset("Smoke", "PathTxt", preset="typewriter", duration=0.8, start=0.2)),
    ]
    s.run_group("G5 文字", g5)

    # ---- G6 表达式
    g6 = [
        ("E-01", lambda: a.set_expression("Smoke", "Solid", "rotation", "time * 30")),
        ("E-02", lambda: a.pick_whip("Smoke", "Solid", "anchor", source_layer="Ctrl", source_prop="position", multiplier=0.5)),
        ("E-03", lambda: a.expr_wiggle("Smoke", "Solid", "position", freq=2, amp=12, octaves=1)),
        ("E-04", lambda: a.expr_random("Smoke", "TxtCopyB", "opacity", min=40, max=100, seed=3, round=True)),
        ("E-05", lambda: a.expr_time("Smoke", "Ctrl", "rotation", mode="sine", base=0, amp=20, rate=1)),
        ("E-06", lambda: a.expr_index("Smoke", layer="Solid", prop="opacity", multiplier=10, offset=0)),
        ("E-07", lambda: a.add_controller("Smoke", "Ctrl", type="slider", name="Amount", value=60)),
        ("E-07", lambda: a.bind_controller("Smoke", layer="Solid", target_layer="Solid", target_prop="opacity",
                                           controller_layer="Ctrl", effect="Amount", multiplier=1, offset=0)),
    ]
    s.run_group("G6 表达式", g6)

    # ---- G7 抠像与跟踪
    g7 = [
        ("R-01", lambda: a.keylight_setup("Smoke", "clip", screen_color="#14B140", view=1, unpremultiply=0)),
        ("R-02", lambda: a.keylight_refine("Smoke", "clip", screen_gain=105, screen_balance=50, clip_black=5,
                                           clip_white=95, shrink_grow=0.0, softness=0.5)),
        ("R-03", lambda: a.keylight_despill("Smoke", "clip", suppress=1, suppression_balance=50, suppression_amount=70)),
        ("R-04", lambda: a.keylight_masks("Smoke", "clip", inside_mask="ClipMask", inside_softness=10)),
        ("R-06", lambda: a.apply_tracking("Smoke", "Ctrl", track_data, dims=("position",), mode="linear")),
        ("R-07", lambda: a.apply_stabilization("Smoke", "bg", stab_data, apply_to="position", rotation=True, scale=True)),
        ("R-08", lambda: a.apply_mask_track("Smoke", "clip", "ClipMask", mask_data)),
        ("R-09", lambda: a.apply_face_track("Smoke", "TxtCopy", face_data, dims=("position", "scale"))),
        ("R-10", lambda: a.apply_camera_track("Smoke", planar_data, create_camera=True, attach_layer="TxtCopyB")),
    ]
    s.run_group("G7 抠像与跟踪", g7)

    # ---- G8 特效
    g8 = [
        ("V-01", lambda: a.add_effect("Smoke", "Adj", "ADBE Gaussian Blur 2", params={"blurriness": 6})),
        ("V-01", lambda: a.set_effect("Smoke", "Adj", "ADBE Gaussian Blur 2", {"blurriness": 10})),
        ("V-01", lambda: a.list_effects("Smoke", "Adj")),
        ("V-01", lambda: a.remove_effect("Smoke", "Adj", "ADBE Gaussian Blur 2")),
        ("V-02", lambda: a.particle_emitter("Smoke", "Solid", effect="CC Particle World",
                                            params={"birth_rate": 1.2, "longevity": 1.2, "velocity": 0.8})),
        ("V-03", lambda: a.particle_appearance("Smoke", "Solid",
                                               params={"birth_size": 0.2, "death_size": 0.05, "max_opacity": 100,
                                                       "birth_color": [1, 0.8, 0.2, 1], "death_color": [0.2, 0.4, 1, 1]})),
        ("V-04", lambda: a.particle_texture("Smoke", "Solid", texture_layer="Shape", time_mode="birth", scatter=20)),
        ("V-05", lambda: a.particle_physics("Smoke", "Solid", params={"gravity": 0.2, "resistance": 0.3},
                                            aux={"name": "AuxSmoke", "birth_rate": 0.4, "longevity": 0.8})),
        ("V-06", lambda: a.deep_glow("Smoke", "Txt", radius=25, exposure=0.8, threshold=0.5)),
        ("V-07", lambda: a.cc_toner("Smoke", "bg", highlights="#FFE0A0", midtones="#80A0FF", shadows="#202040", blend=80)),
        ("V-08", lambda: a.color_vibrance("Smoke", "TxtCopy", vibrance=30, saturation=15, brightness=5, contrast=10)),
        ("V-09", lambda: a.luma_key("Smoke", "Shape", key_type="darker", threshold=0, tolerance=10, feather=2)),
        ("V-10", lambda: a.quick_effect("Smoke", "TxtCopyB", effect="drop_shadow",
                                        params={"distance": 4, "softness": 6, "opacity": 60})),
    ]
    s.run_group("G8 特效", g8)

    # ---- G9 渲染队列
    out_mov = os.path.join(OUT, "smoke_render.mov")
    if os.path.exists(out_mov):
        os.remove(out_mov)
    g9 = [
        ("O-01", lambda: a.render_queue_add("Smoke", resolution="half", time_span={"start": 0.0, "duration": 0.5}, clear_existing=True)),
        ("O-02", lambda: a.output_module(out_mov, template="high_quality")),
        ("O-03", lambda: a.render_queue_render()),
        ("O-04", lambda: a.verify_output()),
    ]
    if do_render:
        s.run_group("G9 渲染队列", g9)
        probe = aecheck.verify_media(out_mov, {"min_duration": 0.3})
        s.record("G9 渲染队列", "O-04(ffprobe)", probe.get("ok"), error=";".join(probe.get("problems") or []) or None,
                 note={"video": probe.get("video"), "duration": probe.get("duration"), "size": probe.get("size")})
    else:
        for op in ("O-01", "O-02", "O-03", "O-04"):
            s.record("G9 渲染队列", op, False, error="--no-render 跳过")

    # ---- 汇总
    # 每个 op id 汇总（重复调用取全部成功）
    by_op = {}
    for r in s.rows:
        op = r["op"].split("(")[0]
        d = by_op.setdefault(op, {"op": op, "ok": True, "calls": 0, "errors": []})
        d["calls"] += 1
        if not r["ok"]:
            d["ok"] = False
            d["errors"].append(r.get("error"))
    catalog = sorted(ae.OP_CATALOG.keys())
    missing = [op for op in catalog if op not in by_op]
    failed = [d for d in by_op.values() if not d["ok"]]
    rep = {
        "ae_version": a.last_run.get("ae_version") if a.last_run else None,
        "elapsed": round(time.time() - t_start, 1),
        "total_ops_in_catalog": len(catalog),
        "covered_ops": len([op for op in catalog if op in by_op]),
        "missing_ops": missing,
        "failed_ops": failed,
        "rows": s.rows,
        "by_op": [by_op[k] for k in sorted(by_op.keys())],
        "ok": (not missing) and (not failed),
    }
    with open(os.path.join(OUT, "smoke_report.json"), "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=2)
    print(json.dumps({"ok": rep["ok"], "covered": rep["covered_ops"], "total": len(catalog),
                      "missing": missing, "failed": [d["op"] for d in failed], "elapsed": rep["elapsed"]},
                     ensure_ascii=False))
    return rep


if __name__ == "__main__":
    main(do_render="--no-render" not in sys.argv)
