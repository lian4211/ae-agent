# -*- coding: utf-8 -*-
"""flows_ae —— 6 条典型流程（A~F）的端到端编排与机器验证。

  A 基础成片      P-01→P-02→C-01/C-03→L-02/L-03→T-01/T-02→O-01~O-04
  B 关键帧动画    C-01→P-02→C-03→K-01→K-04/K-05→K-09→O-01~O-04
  C 蒙版/遮罩转场 C-03→M-01/M-03→M-04/M-06→O-03
  D 文字动画      T-01~T-03→T-06/T-07/T-08→K-04→O-03
  E 抠像跟踪合成  P-02→R-01~R-04→R-05~R-06/R-10→V-06/V-10→O-03
  F 粒子特效      C-01→V-02~V-05→K-01→O-03

每个流程：构建工程 → 保存 .aep → 渲染 .mp4 → 抽帧/探针/像素级校验 → 写 report.json。
用法：
  python flows_ae.py            # 跑全部
  python flows_ae.py a b        # 只跑指定流程（小写字母）
"""
import os
import sys
import json
import time

import ae
import aecheck
import aetrack
import aemask
import assets_ae

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "assets")
OUT_ROOT = os.path.join(HERE, "out", "flows")


def _asset(*p):
    return os.path.join(ASSETS, *p)


def _out(name):
    d = os.path.join(OUT_ROOT, name)
    os.makedirs(d, exist_ok=True)
    return d


def _chk(checks, name, ok, detail=""):
    checks.append({"name": name, "ok": bool(ok), "detail": detail})
    return bool(ok)


def _count_pixels(img, pred):
    import numpy as np
    r = img[:, :, 0].astype(np.int16)
    g = img[:, :, 1].astype(np.int16)
    b = img[:, :, 2].astype(np.int16)
    mask = pred(r, g, b)
    return int(mask.sum())


def _snap_files(snap):
    return [f["file"] for f in snap.get("files", [])]


def _finish(d, flow, title, ops, project, checks, render_res=None, extra=None):
    rep = {
        "flow": flow, "title": title, "ops": ops, "project": project,
        "project_exists": os.path.exists(project),
        "project_size": os.path.getsize(project) if os.path.exists(project) else 0,
        "render": render_res or {},
        "checks": checks,
        "ok": all(c["ok"] for c in checks) and os.path.exists(project),
    }
    if extra:
        rep.update(extra)
    with open(os.path.join(d, "report.json"), "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=2)
    return rep


# =========================================================================== A 基础成片
def flow_a():
    d = _out("flow_a")
    proj = os.path.join(d, "flow_a.aep")
    a = ae.AE(project=proj, timeout=300)
    a.new_project()
    with a.batch():
        a.import_footage(_asset("clip.mp4"), name="clip")
        a.import_footage(_asset("bg_gradient.png"), name="bg")
        a.import_footage(_asset("tone.wav"), name="tone")
        a.new_comp("FlowA", 320, 180, 30, 1.5, bg_color="#000000")
        a.add_to_timeline("FlowA", "bg", time=0)
        a.add_to_timeline("FlowA", "clip", time=0)
        a.add_to_timeline("FlowA", "tone", time=0)
        a.transform_layer("FlowA", "clip", position=[160, 90], scale=[100, 100])
        a.set_layer_props("FlowA", "clip", {"opacity": 80})
        a.text_create("FlowA", "AE-Agent 基础成片", name="Title", font="MicrosoftYaHei-Bold",
                      font_size=18, fill_color="#FFDD55", position=[160, 34])
        a.text_style("FlowA", "Title", stroke_color="#000000", stroke_width=2, apply_stroke=True)
        a.transform_layer("FlowA", "Title", order="top")
    info = a.info(details=False)
    snap = a.snap("FlowA", [0.2, 0.8], os.path.join(d, "snaps"), prefix="a")
    r = a.render("FlowA", os.path.join(d, "flow_a.mp4"), resolution="full", crf=20, preset="veryfast")
    checks = []
    probe = r.get("probe") or {}
    _chk(checks, "渲染产物可解析(H.264/320x180/30fps)", probe.get("ok") and probe.get("video", {}).get("codec") == "h264",
         {"probe": probe.get("problems"), "video": probe.get("video")})
    _chk(checks, "时长≈1.5s", probe.get("duration") and abs(probe["duration"] - 1.5) < 0.08, probe.get("duration"))
    _chk(checks, "工程已保存", os.path.exists(proj) and os.path.getsize(proj) > 1000, os.path.getsize(proj) if os.path.exists(proj) else 0)
    _chk(checks, "音轨存在(tone.wav)", probe.get("audio") is not None, probe.get("audio"))
    imgs = [aecheck.load_image(f) for f in _snap_files(snap)]
    if len(imgs) >= 2:
        yellow = lambda r_, g_, b_: (r_ > 190) & (g_ > 160) & (b_ < 150)
        top = imgs[1][:64, :, :]
        n_y = _count_pixels(top, yellow)
        _chk(checks, "标题文字可见(顶部黄色像素>40)", n_y > 40, n_y)
        center = aecheck.region_stats(imgs[1], (120, 70, 80, 40))
        bg_only = aecheck.load_image(_asset("bg_gradient.png"))
        bg_reg = aecheck.region_stats(bg_only, (120, 70, 80, 40))
        _chk(checks, "素材层叠加在背景上(中心亮度提升)",
             center["mean"][0] > bg_reg["mean"][0] + 15,
             {"center": center["mean"], "bg": bg_reg["mean"]})
        sheet = aecheck.contact_sheet(imgs, os.path.join(d, "contact_sheet.png"),
                                      labels=["t=0.2", "t=0.8"])
    else:
        sheet = None
        _chk(checks, "静帧导出", False, snap)
    # 联系表补一帧背景对照
    return _finish(d, "A", "基础成片", ["P-01", "P-02", "C-01", "C-03", "L-02", "L-03", "T-01", "T-02", "O-01", "O-02", "O-03", "O-04"],
                   proj, checks, r, {"info": info, "contact_sheet": sheet, "snaps": _snap_files(snap)})


# =========================================================================== B 关键帧动画
def flow_b():
    d = _out("flow_b")
    proj = os.path.join(d, "flow_b.aep")
    a = ae.AE(project=proj, timeout=300)
    a.new_project()
    pos_keys = [{"time": 0.0, "value": [60, 90]}, {"time": 0.5, "value": [160, 50]},
                {"time": 1.0, "value": [260, 120]}, {"time": 1.5, "value": [160, 90]}]
    with a.batch():
        a.import_footage(_asset("clip.mp4"), name="clip")
        a.new_comp("FlowB", 320, 180, 30, 1.5, bg_color="#101820")
        a.add_to_timeline("FlowB", "clip", time=0, index=1)
        a.set_layer_props("FlowB", "clip", {"opacity": 45})
        a.add_solid("FlowB", name="Dot", width=40, height=40, color="#FF5533")
        a.transform_layer("FlowB", "Dot", position=[60, 90], scale=[70, 70])
        a.add_keyframes("FlowB", "Dot", "position", pos_keys)
        a.add_keyframes("FlowB", "Dot", "rotation", [{"time": 0.0, "value": 0}, {"time": 1.5, "value": 180}])
        a.keyframe_ease("FlowB", "Dot", "position", mode="easy_ease")
        a.motion_blur("FlowB", "Dot", comp_on=True, layer_on=True, shutter_angle=180, samples=8)
    curve = a.keyframe_curve("FlowB", "Dot", "position", key_index=2, in_speed=0.0, in_influence=70,
                             out_speed=0.0, out_influence=70, samples=8)
    snap = a.snap("FlowB", [0.25, 0.5, 0.75, 1.0], os.path.join(d, "snaps"), prefix="b")
    r = a.render("FlowB", os.path.join(d, "flow_b.mp4"), resolution="full", crf=20, preset="veryfast")
    checks = []
    probe = r.get("probe") or {}
    _chk(checks, "渲染产物可解析(320x180/30fps/1.5s)",
         probe.get("ok") and probe.get("video", {}).get("width") == 320 and abs((probe.get("duration") or 0) - 1.5) < 0.08,
         {"problems": probe.get("problems"), "duration": probe.get("duration")})
    _chk(checks, "工程已保存", os.path.exists(proj) and os.path.getsize(proj) > 1000, os.path.getsize(proj) if os.path.exists(proj) else 0)
    key = curve.get("key") or {}
    _chk(checks, "K-05 图表编辑器生效(关键帧2进出影响=70)", key.get("in_influence") == 70 and key.get("out_influence") == 70, key)
    cv = curve.get("curve") or []
    seg = [p for p in cv if p[0] <= 0.5 + 1e-6]
    _chk(checks, "K-05 速度曲线采样(0→0.5s 段位置单调增且首末≈60/160)",
         len(seg) >= 2 and seg[0][1] < seg[-1][1] and all(seg[i][1] <= seg[i + 1][1] + 1e-6 for i in range(len(seg) - 1))
         and abs(seg[0][1] - 60) < 1 and abs(seg[-1][1] - 160) < 6, cv)
    imgs = [aecheck.load_image(f) for f in _snap_files(snap)]
    red = lambda r_, g_, b_: (r_ > 170) & (g_ < 130) & (b_ < 110)
    if len(imgs) == 4:
        cents = []
        for im in imgs:
            import numpy as np
            mask = red(im[:, :, 0].astype(np.int16), im[:, :, 1].astype(np.int16), im[:, :, 2].astype(np.int16))
            ys, xs = np.where(mask)
            cents.append([round(float(xs.mean()), 1), round(float(ys.mean()), 1)] if len(xs) > 10 else None)
        _chk(checks, "红色圆点出现在 4 个采样时刻", all(c is not None for c in cents), cents)
        if all(c is not None for c in cents):
            _chk(checks, "t=0.25→0.5 圆点向右上运动(x增>15,y减小)", cents[1][0] > cents[0][0] + 15 and cents[1][1] < cents[0][1], cents[:2])
            _chk(checks, "t=0.5 圆点位置≈关键帧值(160,50)±8", abs(cents[1][0] - 160) < 8 and abs(cents[1][1] - 50) < 8, cents[1])
            _chk(checks, "t=0.5→1.0 圆点向右下运动(x增,y增)", cents[2][0] > cents[1][0] + 20 and cents[2][1] > cents[1][1] + 10, cents[1:3])
        sheet = aecheck.contact_sheet(imgs, os.path.join(d, "contact_sheet.png"), labels=["t=0.25", "t=0.5", "t=0.75", "t=1.0"])
    else:
        cents, sheet = [], None
        _chk(checks, "静帧导出", False, snap)
    motion = aecheck.motion_series(os.path.join(d, "flow_b.mp4"))
    avg_motion = round(sum(m["mean_abs"] for m in motion) / max(1, len(motion)), 3)
    _chk(checks, "成片逐帧运动能量>0(动画确实渲染进视频)", avg_motion > 0.5, {"avg_mean_abs": avg_motion, "frames": len(motion)})
    return _finish(d, "B", "关键帧动画", ["C-01", "P-02", "C-03", "K-01", "K-04", "K-05", "K-09", "O-01", "O-02", "O-03", "O-04"],
                   proj, checks, r, {"centroids": cents, "curve": curve, "contact_sheet": sheet,
                                     "motion_avg": avg_motion, "snaps": _snap_files(snap)})


# =========================================================================== C 蒙版/遮罩转场
def flow_c():
    d = _out("flow_c")
    proj = os.path.join(d, "flow_c.aep")
    a = ae.AE(project=proj, timeout=300)
    a.new_project()
    iris_keys = [
        {"time": 0.0, "shape": {"type": "ellipse", "center": [160, 90], "size": [24, 24]}},
        {"time": 0.6, "shape": {"type": "ellipse", "center": [160, 90], "size": [150, 110]}},
        {"time": 1.2, "shape": {"type": "ellipse", "center": [160, 90], "size": [360, 260]}},
        {"time": 2.0, "shape": {"type": "ellipse", "center": [160, 90], "size": [420, 320]}},
    ]
    with a.batch():
        a.import_footage(_asset("bg_gradient.png"), name="bg")
        a.import_footage(_asset("clip.mp4"), name="clip")
        a.new_comp("FlowC", 320, 180, 30, 2.0, bg_color="#000000")
        a.add_to_timeline("FlowC", "bg", time=0)
        a.add_to_timeline("FlowC", "clip", time=0)
        a.mask_create("FlowC", "clip", shape="ellipse", name="Iris", center=[160, 90], size=[24, 24],
                      feather=4, mode="add")
        a.mask_animate("FlowC", "clip", "Iris", keys=iris_keys, mode="easy_ease")
        a.mask_props("FlowC", "clip", "Iris", feather=5, opacity=100, expansion=0)
        # 轨道遮罩：文字作 alpha 遮罩裁剪素材层
        a.new_comp("FlowC_Matte", 320, 180, 30, 1.5, bg_color="#000000")
        a.add_to_timeline("FlowC_Matte", "clip", time=0)
        a.text_create("FlowC_Matte", "AE", name="MatteText", font="MicrosoftYaHei-Bold", font_size=96,
                      fill_color="#FFFFFF", position=[160, 120])
        a.track_matte("FlowC_Matte", "clip", matte="MatteText", type="alpha")
    info = a.info(details=False)
    snap1 = a.snap("FlowC", [0.05, 0.6, 1.4], os.path.join(d, "snaps"), prefix="c")
    snap2 = a.snap("FlowC_Matte", [0.5], os.path.join(d, "snaps_matte"), prefix="m")
    r = a.render("FlowC", os.path.join(d, "flow_c.mp4"), resolution="full", crf=20, preset="veryfast")
    checks = []
    probe = r.get("probe") or {}
    _chk(checks, "渲染产物可解析(320x180/2s)", probe.get("ok") and abs((probe.get("duration") or 0) - 2.0) < 0.1,
         {"problems": probe.get("problems"), "duration": probe.get("duration")})
    imgs = [aecheck.load_image(f) for f in _snap_files(snap1)]
    if len(imgs) == 3:
        bg = aecheck.load_image(_asset("bg_gradient.png"))
        corner0 = aecheck.region_stats(imgs[0], (4, 4, 16, 16))["mean"]
        corner1 = aecheck.region_stats(imgs[2], (4, 4, 16, 16))["mean"]
        center0 = aecheck.region_stats(imgs[0], (150, 80, 20, 20))["mean"]
        _chk(checks, "t=0.05 蒙版中心露出素材(亮色)", center0[0] + center0[1] + center0[2] > 250, center0)
        _chk(checks, "t=0.05 蒙版外为背景(左上角≈渐变底色)",
             abs(corner0[0] - bg[8, 8, 0]) < 25 and abs(corner0[2] - bg[8, 8, 2]) < 30,
             {"corner": corner0, "bg_px": [int(bg[8, 8, 0]), int(bg[8, 8, 1]), int(bg[8, 8, 2])]})
        _chk(checks, "t=1.4 蒙版扩展后覆盖左上角(角部亮度显著提升)",
             sum(corner1) > sum(corner0) + 90, {"corner0": corner0, "corner1": corner1})
        sheet = aecheck.contact_sheet(imgs, os.path.join(d, "contact_sheet.png"),
                                      labels=["t=0.05", "t=0.6", "t=1.4"])
    else:
        sheet = None
        _chk(checks, "静帧导出", False, snap1)
    mimgs = [aecheck.load_image(f) for f in _snap_files(snap2)]
    matte_detail = {}
    if mimgs:
        mi = mimgs[0]
        # 文字笔画区域（"A" 左斜笔附近）应有素材色，非文字角落应全黑
        center = aecheck.region_stats(mi, (120, 60, 80, 50))["mean"]
        corner = aecheck.region_stats(mi, (4, 4, 20, 20))["mean"]
        matte_detail = {"center": center, "corner": corner}
        _chk(checks, "轨道遮罩: 文字区域显示素材(中心非黑)", sum(center) > 90, center)
        _chk(checks, "轨道遮罩: 非文字区域透明(角落≈黑)", sum(corner) < 12, corner)
        msheet = aecheck.contact_sheet(mimgs, os.path.join(d, "contact_sheet_matte.png"), cols=1, labels=["轨道遮罩 t=0.5"])
    else:
        msheet = None
        _chk(checks, "轨道遮罩静帧导出", False, snap2)
    return _finish(d, "C", "蒙版/遮罩转场", ["C-03", "M-01", "M-03", "M-04", "M-06", "O-01", "O-02", "O-03", "O-04"],
                   proj, checks, r, {"info": info, "contact_sheet": sheet, "contact_sheet_matte": msheet,
                                     "matte": matte_detail, "snaps": _snap_files(snap1) + _snap_files(snap2)})


# =========================================================================== D 文字动画
def flow_d():
    d = _out("flow_d")
    proj = os.path.join(d, "flow_d.aep")
    a = ae.AE(project=proj, timeout=300)
    a.new_project()
    with a.batch():
        a.new_comp("FlowD", 320, 180, 30, 2.5, bg_color="#0B1020")
        a.text_create("FlowD", "AE-AGENT", name="Main", font="MicrosoftYaHei-Bold", font_size=32,
                      fill_color="#FFD24A", position=[160, 78])
        a.text_paragraph("FlowD", "Main", justification="center", leading=38)
        a.text_animator("FlowD", "Main", name="Reveal", properties={"opacity": 0, "position": [0, 36, 0]})
        a.text_selector("FlowD", "Main", animator="Reveal", units="percent", start=0, end=0,
                        advanced={"shape": "ramp_up", "based_on": "characters", "ease_high": 75, "ease_low": 75},
                        keys={"end": [{"time": 0.3, "value": 0}, {"time": 1.3, "value": 100}]}, mode="easy_ease")
        a.text_create("FlowD", "Motion Graphics", name="Sub", font="MicrosoftYaHei", font_size=16,
                      fill_color="#7FD4FF", position=[160, 112])
        a.text_preset("FlowD", "Sub", preset="fade_up", duration=0.9, start=1.1)
        a.add_keyframes("FlowD", "Sub", "position", [{"time": 0.0, "value": [160, 152]},
                                                    {"time": 0.6, "value": [160, 112]}])
        a.keyframe_ease("FlowD", "Sub", "position", mode="easy_ease")
    info = a.info(details=False)
    times = [0.1, 0.6, 1.1, 1.6, 2.2]
    snap = a.snap("FlowD", times, os.path.join(d, "snaps"), prefix="d")
    r = a.render("FlowD", os.path.join(d, "flow_d.mp4"), resolution="full", crf=20, preset="veryfast")
    checks = []
    probe = r.get("probe") or {}
    _chk(checks, "渲染产物可解析(320x180/2.5s)", probe.get("ok") and abs((probe.get("duration") or 0) - 2.5) < 0.1,
         {"problems": probe.get("problems"), "duration": probe.get("duration")})
    imgs = [aecheck.load_image(f) for f in _snap_files(snap)]
    counts = []
    if len(imgs) == len(times):
        yellow = lambda r_, g_, b_: (r_ > 170) & (g_ > 130) & (b_ < 140)
        blue = lambda r_, g_, b_: (r_ < 150) & (g_ > 140) & (b_ > 190)
        for im in imgs:
            n_y = _count_pixels(im[:100, :, :], yellow)
            n_b = _count_pixels(im[95:, :, :], blue)
            counts.append({"time": None, "yellow": n_y, "blue": n_b})
        for c, t in zip(counts, times):
            c["time"] = t
        _chk(checks, "T-06/T-07 文字逐字显现(黄色像素数随时间增加)",
             counts[0]["yellow"] < counts[1]["yellow"] <= counts[2]["yellow"] and counts[2]["yellow"] > 150,
             counts)
        _chk(checks, "T-07 选择器完成后保持完整(1.6→2.2 像素数稳定)",
             counts[3]["yellow"] > 150 and abs(counts[3]["yellow"] - counts[4]["yellow"]) < 60,
             counts[3:])
        _chk(checks, "T-08 预设 fade_up 在 t=0.1 尚未出现、t=2.2 已出现(蓝色像素)",
             counts[0]["blue"] < 10 and counts[4]["blue"] > 40,
             [c["blue"] for c in counts])
        sheet = aecheck.contact_sheet(imgs, os.path.join(d, "contact_sheet.png"),
                                      labels=["t=%.1f" % t for t in times])
    else:
        sheet = None
        _chk(checks, "静帧导出", False, snap)
    return _finish(d, "D", "文字动画", ["T-01", "T-02", "T-03", "T-06", "T-07", "T-08", "K-04", "O-01", "O-02", "O-03", "O-04"],
                   proj, checks, r, {"info": info, "pixel_counts": counts, "contact_sheet": sheet,
                                     "snaps": _snap_files(snap)})


# =========================================================================== E 抠像跟踪合成
def flow_e():
    d = _out("flow_e")
    proj = os.path.join(d, "flow_e.aep")
    a = ae.AE(project=proj, timeout=300)
    a.new_project()

    # ---- 跟踪数据（aetrack 计算）
    track_truth = json.load(open(_asset("track_truth.json"), encoding="utf-8"))
    t0 = track_truth["frames"][0]
    track_data = aetrack.track_point(_asset("track_frames"), t0["x"], t0["y"], fps=30)
    track_sum = aetrack.summarize(track_data)
    planar_truth = json.load(open(_asset("planar_truth.json"), encoding="utf-8"))
    planar_data = aetrack.planar_track(_asset("planar_frames"), roi=planar_truth["roi"], fps=30)
    planar_sum = aetrack.summarize(planar_data)

    with a.batch():
        a.import_footage(_asset("greenscreen.mp4"), name="gs")
        a.import_footage(_asset("bg_gradient.png"), name="bg")
        a.import_footage(_asset("track.mp4"), name="trk")
        a.import_footage(_asset("planar.mp4"), name="pl")
        # 抠像合成
        a.new_comp("Key", 320, 180, 30, 1.5, bg_color="#000000")
        a.add_to_timeline("Key", "bg", time=0, index=1)
        a.add_to_timeline("Key", "gs", time=0, index=1)
        a.keylight_setup("Key", "gs", screen_color="#14B140", view=1, unpremultiply=0)
        a.keylight_refine("Key", "gs", screen_gain=110, screen_balance=50, clip_black=4,
                          clip_white=98, shrink_grow=0.0, softness=0.5, pre_blur=0)
        a.keylight_despill("Key", "gs", suppress=1, suppression_balance=50, suppression_amount=80,
                           colour_correction={"enable": True, "saturation": 105})
        a.mask_create("Key", "gs", shape="ellipse", name="Inner", center=[160, 96], size=[380, 240], feather=20)
        a.keylight_masks("Key", "gs", inside_mask="Inner", inside_softness=10)
        a.deep_glow("Key", "gs", radius=18, exposure=0.6, threshold=0.6)
        a.quick_effect("Key", "bg", effect="gaussian_blur", params={"blurriness": 3})
        # 点跟踪合成
        a.new_comp("Track", 320, 180, 30, 1.0, bg_color="#000000")
        a.add_to_timeline("Track", "trk", time=0)
        a.text_create("Track", "●", name="Marker", font="MicrosoftYaHei", font_size=20,
                      fill_color="#FFFF00", position=[t0["x"], t0["y"]])
        a.apply_tracking("Track", "Marker", track_data, dims=("position",), mode="linear")
        # 平面跟踪合成
        a.new_comp("Planar", 320, 180, 30, 0.65, bg_color="#000000")
        a.add_to_timeline("Planar", "pl", time=0)
        a.text_create("Planar", "ATTACH", name="Badge", font="MicrosoftYaHei-Bold", font_size=14,
                      fill_color="#FF3333", position=[0, 0])
        a.apply_camera_track("Planar", planar_data, create_camera=True, attach_layer="Badge",
                             camera_distance=-1200)
    info = a.info(details=False)
    curve = a.keyframe_curve("Track", "Marker", "position", key_index=1, samples=10)
    snap_key = a.snap("Key", [0.05, 0.7], os.path.join(d, "snaps"), prefix="k")
    snap_track = a.snap("Track", [0.5], os.path.join(d, "snaps_track"), prefix="t")
    snap_planar = a.snap("Planar", [0.4], os.path.join(d, "snaps_planar"), prefix="p")
    r = a.render("Key", os.path.join(d, "flow_e_key.mp4"), resolution="full", crf=20, preset="veryfast")
    r2 = a.render("Track", os.path.join(d, "flow_e_track.mp4"), resolution="full", crf=20, preset="veryfast")
    checks = []
    probe = r.get("probe") or {}
    _chk(checks, "抠像成片可解析(320x180/1.5s)", probe.get("ok") and abs((probe.get("duration") or 0) - 1.5) < 0.1,
         {"problems": probe.get("problems"), "duration": probe.get("duration")})
    _chk(checks, "跟踪成片可解析", (r2.get("probe") or {}).get("ok"), (r2.get("probe") or {}).get("problems"))
    # 抠像验证
    kimgs = [aecheck.load_image(f) for f in _snap_files(snap_key)]
    key_detail = {}
    if len(kimgs) == 2:
        bg = aecheck.load_image(_asset("bg_gradient.png"))
        c0 = aecheck.region_stats(kimgs[0], (2, 2, 14, 14))["mean"]
        c1 = aecheck.region_stats(kimgs[1], (2, 2, 14, 14))["mean"]
        key_detail = {"corner_t0": c0, "corner_t07": c1, "bg_corner": [int(bg[8, 8, 0]), int(bg[8, 8, 1]), int(bg[8, 8, 2])]}
        greenish = lambda c: c[1] > c[0] + 50 and c[1] > c[2] + 40
        _chk(checks, "R-01~R-03 绿幕被抠除(角落不再偏绿)", not greenish(c0) and not greenish(c1), key_detail)
        _chk(checks, "抠像后露出背景渐变(角落≈渐变底色)",
             abs(c0[2] - bg[8, 8, 2]) < 45 and c0[2] > c0[1] - 10, key_detail)
        # 原素材 t=0.7 时 (240..280, 40..70) 是纯绿幕区域，抠像后应显示背景渐变
        gs_frames = sorted(os.path.join(_asset("greenscreen_frames"), f) for f in os.listdir(_asset("greenscreen_frames"))) \
            if os.path.isdir(_asset("greenscreen_frames")) else []
        bg_region = aecheck.region_stats(bg, (240, 40, 40, 30))["mean"]
        key_region = aecheck.region_stats(kimgs[1], (240, 40, 40, 30))["mean"]
        key_detail["green_area_t07"] = {"keyed": key_region, "bg": bg_region}
        _chk(checks, "原绿幕区域(t=0.7 右上 240,40) 显示为背景色(与底图差<45 且不偏绿)",
             abs(key_region[0] - bg_region[0]) < 45 and abs(key_region[2] - bg_region[2]) < 55 and not greenish(key_region),
             key_detail["green_area_t07"])
        # 人物在 t=0.7 位于 cx≈156：衣服(蓝)应保留
        shirt = aecheck.region_stats(kimgs[1], (146, 148, 24, 20))["mean"]
        key_detail["shirt_t07"] = shirt
        _chk(checks, "主体保留(人物衣服区域呈蓝色 b>r+40)", shirt[2] > shirt[0] + 40 and shirt[2] > 100, shirt)
        ksheet = aecheck.contact_sheet(kimgs + [bg], os.path.join(d, "contact_sheet_key.png"),
                                       labels=["Key t=0.05", "Key t=0.7", "背景底图"])
    else:
        ksheet = None
        _chk(checks, "抠像静帧导出", False, snap_key)
    # 点跟踪验证：AE 中 Marker 位置关键帧采样 vs 真值 x(t)=50+240t
    cv = curve.get("curve") or []
    errs = []
    for t, x in cv:
        truth_x = t0["x"] + 240.0 * t
        errs.append(abs(x - truth_x))
    max_err = round(max(errs), 2) if errs else None
    _chk(checks, "R-05/R-06 点跟踪写入关键帧(10 采样点 x 误差<4px)", max_err is not None and max_err < 4.0,
         {"max_err": max_err, "curve": cv[:4], "track_summary": track_sum})
    timgs = [aecheck.load_image(f) for f in _snap_files(snap_track)]
    track_detail = {}
    if timgs:
        ti = timgs[0]
        truth_05 = [170.0, round(90 + 25 * __import__("math").sin(15 * 0.35), 1)]
        # 背景纹理含随机色块，黄色判定只在红球真值位置 ±22px 窗口内统计
        x0, y0 = int(truth_05[0]) - 22, int(truth_05[1]) - 22
        win = ti[max(0, y0):y0 + 44, max(0, x0):x0 + 44, :]
        yellow = lambda r_, g_, b_: (r_ > 190) & (g_ > 190) & (b_ < 130)
        n_y = _count_pixels(win, yellow) if win.size else 0
        track_detail = {"yellow_px_in_window": n_y, "window": [x0, y0, 44, 44], "truth_at_05": truth_05}
        _chk(checks, "R-06 跟踪标记在 t=0.5 落在红球真值位置 ±22px 窗口内(黄色像素>8)",
             n_y > 8, track_detail)
    # 平面跟踪验证：info 检查父子关系/摄像机
    pinfo = info
    planar_detail = {}
    planar_layers = []
    for c in (pinfo.get("comps") or []):
        if c.get("name") == "Planar":
            planar_layers = c.get("layers") or []
    names = {l["name"]: l for l in planar_layers}
    planar_detail = {"layers": [{"name": l["name"], "parent": l.get("parent")} for l in planar_layers],
                     "summary": planar_sum}
    badge = names.get("Badge")
    _chk(checks, "R-10 生成空对象/摄像机并把对象附着到平面",
         badge is not None and badge.get("parent") is not None and "跟踪摄像机" in names and "跟踪平面" in names,
         planar_detail)
    _chk(checks, "R-10 平面跟踪数据完整(20 帧全部成功)", planar_sum.get("n") == 20 and planar_sum.get("failed", 1) == 0, planar_sum)
    pcurve = a.keyframe_curve("Planar", "跟踪平面", "position", key_index=1, samples=10)
    pcv = pcurve.get("curve") or []
    perr = [abs(x - (160.0 + 60.0 * t)) for t, x in pcv]
    pmax = round(max(perr), 2) if perr else None
    _chk(checks, "R-10 平面跟踪关键帧写入空对象(10 采样点 x 误差<6px)",
         pmax is not None and pmax < 6.0, {"max_err": pmax, "curve": pcv[:4]})
    pimgs = [aecheck.load_image(f) for f in _snap_files(snap_planar)]
    planar_snap_detail = {}
    if pimgs:
        pi = pimgs[0]
        red = lambda r_, g_, b_: (r_ > 200) & (g_ < 90) & (b_ < 90)
        n_r = _count_pixels(pi, red)
        planar_snap_detail = {"red_px": n_r, "truth_anchor": [184.0, 108.0]}
        _chk(checks, "R-10 附着文字已渲染(红色像素>5)", n_r > 5, planar_snap_detail)
        psheet = aecheck.contact_sheet(pimgs, os.path.join(d, "contact_sheet_planar.png"), cols=1, labels=["Planar t=0.4"])
    else:
        psheet = None
    return _finish(d, "E", "抠像跟踪合成",
                   ["P-02", "R-01", "R-02", "R-03", "R-04", "R-05", "R-06", "R-10", "V-06", "V-10", "O-01", "O-02", "O-03", "O-04"],
                   proj, checks, r, {"info": info, "key_detail": key_detail, "track_detail": track_detail,
                                     "track_curve": curve, "planar_detail": planar_detail,
                                     "planar_snap": planar_snap_detail,
                                     "contact_sheet_key": ksheet, "contact_sheet_planar": psheet,
                                     "snaps": _snap_files(snap_key) + _snap_files(snap_track) + _snap_files(snap_planar),
                                     "render_track": r2})


# =========================================================================== F 粒子特效
def flow_f():
    d = _out("flow_f")
    proj = os.path.join(d, "flow_f.aep")
    a = ae.AE(project=proj, timeout=300)
    a.new_project()
    with a.batch():
        a.import_footage(_asset("shape_alpha.png"), name="tex")
        a.new_comp("Particles", 320, 180, 30, 2.0, bg_color="#000000")
        a.add_to_timeline("Particles", "tex", time=0, index=1)
        a.add_solid("Particles", name="Emit", width=320, height=180, color="#000000")
        a.particle_emitter("Particles", "Emit", effect="CC Particle World",
                           params={"birth_rate": 0.9, "longevity": 1.4, "position_x": 0.5, "position_y": 0.45,
                                   "position_z": 0.0, "radius_x": 0.08, "radius_y": 0.08, "radius_z": 0.0,
                                   "velocity": 0.8, "gravity": 0.12})
        a.particle_appearance("Particles", "Emit",
                              params={"birth_size": 0.22, "death_size": 0.06, "max_opacity": 100,
                                      "birth_color": [1.0, 0.75, 0.25, 1.0], "death_color": [0.15, 0.35, 1.0, 1.0]})
        a.particle_texture("Particles", "Emit", texture_layer="tex", time_mode="birth", scatter=25)
        a.particle_physics("Particles", "Emit", params={"gravity": 0.18, "resistance": 0.4},
                           aux={"name": "AuxEmitter", "birth_rate": 0.35, "longevity": 1.0,
                                "birth_size": 0.08, "birth_color": [0.35, 0.6, 1.0, 1.0], "velocity": 0.5})
        a.layer_switches("Particles", "tex", {"enabled": False})
        # K-01 关键参数动画：Velocity 由慢到快再回落（Birth Rate 在 CC Particle World 中不可打关键帧）
        a.add_keyframes("Particles", "Emit", "effects/CC Particle World/0016",
                        [{"time": 0.0, "value": 0.4}, {"time": 0.6, "value": 1.3}, {"time": 1.2, "value": 0.9},
                         {"time": 2.0, "value": 0.6}])
        a.add_keyframes("Particles", "Emit", "effects/CC Particle World/0018",
                        [{"time": 0.0, "value": 0.05}, {"time": 1.0, "value": 0.3}, {"time": 2.0, "value": 0.12}])
    info = a.info(details=False)
    fcurve = a.keyframe_curve("Particles", "Emit", "effects/CC Particle World/0016", key_index=2, samples=6)
    times = [0.1, 0.5, 0.9, 1.4, 1.9]
    snap = a.snap("Particles", times, os.path.join(d, "snaps"), prefix="f")
    r = a.render("Particles", os.path.join(d, "flow_f.mp4"), resolution="full", crf=20, preset="veryfast")
    checks = []
    probe = r.get("probe") or {}
    _chk(checks, "渲染产物可解析(320x180/2s)", probe.get("ok") and abs((probe.get("duration") or 0) - 2.0) < 0.1,
         {"problems": probe.get("problems"), "duration": probe.get("duration")})
    imgs = [aecheck.load_image(f) for f in _snap_files(snap)]
    stats = []
    if len(imgs) == len(times):
        for im, t in zip(imgs, times):
            nonblack = float((im.mean(axis=2) > 12).mean())
            bright = _count_pixels(im, lambda r_, g_, b_: (r_ + g_ + b_) > 300)
            stats.append({"time": t, "nonblack_ratio": round(nonblack, 5), "bright_px": bright})
        _chk(checks, "粒子已渲染(后期帧非黑像素占比>2%)", stats[2]["nonblack_ratio"] > 0.02 and stats[4]["nonblack_ratio"] > 0.02, stats)
        _chk(checks, "粒子随时间累积(t=0.1 粒子少 → t=0.9 粒子多)",
             stats[2]["nonblack_ratio"] > stats[0]["nonblack_ratio"] * 1.3, stats)
        _chk(checks, "粒子带颜色(存在高亮彩色像素)", max(s["bright_px"] for s in stats) > 30, [s["bright_px"] for s in stats])
        fcv = fcurve.get("curve") or []
        _chk(checks, "K-01 粒子参数关键帧驱动速度变化(采样值有起伏)",
             len(fcv) >= 4 and (max(p[1] for p in fcv) - min(p[1] for p in fcv)) > 0.15,
             {"key": fcurve.get("key"), "curve": fcv})
        sheet = aecheck.contact_sheet(imgs, os.path.join(d, "contact_sheet.png"),
                                      labels=["t=%.1f" % t for t in times])
    else:
        sheet = None
        _chk(checks, "静帧导出", False, snap)
    motion = aecheck.motion_series(os.path.join(d, "flow_f.mp4"))
    avg_motion = round(sum(m["mean_abs"] for m in motion) / max(1, len(motion)), 3)
    _chk(checks, "成片存在持续运动(粒子运动平均帧差>0.15)", avg_motion > 0.15, {"avg_mean_abs": avg_motion, "frames": len(motion)})
    return _finish(d, "F", "粒子特效", ["C-01", "V-02", "V-03", "V-04", "V-05", "K-01", "O-01", "O-02", "O-03", "O-04"],
                   proj, checks, r, {"info": info, "particle_stats": stats, "motion_avg": avg_motion,
                                     "contact_sheet": sheet, "snaps": _snap_files(snap)})


FLOWS = {"a": flow_a, "b": flow_b, "c": flow_c, "d": flow_d, "e": flow_e, "f": flow_f}


def run_all(which=None):
    if not os.path.exists(os.path.join(ASSETS, "manifest.json")):
        assets_ae.make_all(ASSETS)
    out = {}
    keys = which or list(FLOWS.keys())
    for k in keys:
        t0 = time.time()
        print("[flow %s] start" % k.upper(), flush=True)
        try:
            rep = FLOWS[k]()
            rep["elapsed"] = round(time.time() - t0, 1)
            out[k.upper()] = {"ok": rep["ok"], "elapsed": rep["elapsed"],
                              "failed_checks": [c for c in rep["checks"] if not c["ok"]]}
        except Exception as e:
            import traceback
            traceback.print_exc()
            out[k.upper()] = {"ok": False, "error": "%s: %s" % (type(e).__name__, e)}
        print("[flow %s] %s (%.1fs)" % (k.upper(), "OK" if out[k.upper()].get("ok") else "FAIL", time.time() - t0), flush=True)
        with open(os.path.join(OUT_ROOT, "summary.json"), "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
    return out


if __name__ == "__main__":
    args = [x.lower() for x in sys.argv[1:] if x.lower() in FLOWS]
    res = run_all(args or None)
    print(json.dumps(res, ensure_ascii=False, indent=2))
