"""
ae_mcp.py —— ae-agent MCP 服务（stdio）

把 AE 无界面批处理能力暴露成 MCP 工具，供任意 MCP 客户端（Agent）调用：
  ae_ops            列出 77 项操作目录（编号 / 分组 / 名称 / Python 入口）
  ae_run_ops        以原始操作列表执行 AE 批处理（ops=[{"op":"C-01","params":{...}}]），一次启动完成多条
  ae_info           读取工程结构快照（合成/图层/效果/蒙版/文本）
  ae_render         O-01→O-04 端到端渲染导出（.mp4/.mov/目录 PNG 序列）并校验
  ae_verify         用 ffprobe + 可选像素断言校验任意媒体文件
  ae_track          跟踪数据计算（point/flow/mask/stabilize/faces/planar，纯 Python）
  ae_text_outlines  文字 → 轮廓（M-07 的 contours 载荷，纯 Python）
  ae_auto_trace     位图 → 轮廓（M-08 的 contours 载荷，纯 Python）
  ae_flow           运行需求文档典型流程 A~F 之一（真实 AE 端到端验收）
  ae_smoke          运行 77 项全量冒烟（真实 AE，约 150 秒）

注意：ae_run_ops / ae_info / ae_render / ae_flow / ae_smoke 会启动 AfterFX.exe，
需要在真实桌面会话中运行（不要放进沙箱/服务容器）。
"""
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("ae-agent")


def _j(obj):
    return json.dumps(obj, ensure_ascii=False)


@mcp.tool()
def ae_ops(group: str = "") -> str:
    """列出操作目录（77 项）。group 可过滤分组前缀，如 "2.5"、"R-"、"2.8 抠像"。"""
    import ae
    rows = []
    for op, (g, title) in ae.OP_CATALOG.items():
        if group and not (group in g or group in op or group in title):
            continue
        rows.append({"id": op, "group": g, "title": title})
    return _j({"total": len(ae.OP_CATALOG), "count": len(rows), "ops": rows})


@mcp.tool()
def ae_run_ops(project: str, ops: list, save: bool = True, reuse: bool = True,
               timeout: int = 300) -> str:
    """在 AE 中按序执行一批操作（单次启动，约 6~17 秒）。

    project: .aep 工程路径（不存在则新建；存在且 reuse=True 则打开复用）
    ops: [{"op": "C-01", "params": {"name": "main", "width": 320, "height": 180, "duration": 1}}, ...]
    reuse=False 时不复用已有工程（配合 P-01 新建）。
    返回 {ok, results:[{op, ok, data|error, line, ms}], saved, meta, elapsed}。
    """
    import aebridge
    ops = ops or []
    if not isinstance(ops, list):
        return _j({"ok": False, "error": "ops 必须是列表"})
    for i, it in enumerate(ops):
        if not isinstance(it, dict) or "op" not in it:
            return _j({"ok": False, "error": "ops[%d] 缺少 op 字段" % i})
    project = os.path.abspath(project)
    task = {"ops": ops}
    if reuse and os.path.exists(project):
        task["open"] = project
    else:
        task["new"] = True
    if save:
        task["save"] = project
    r = aebridge.run_task(task, timeout=timeout)
    out = {"ok": bool(r.get("ok")), "results": r.get("results") or [],
           "saved": r.get("saved"), "meta": r.get("meta"),
           "elapsed": r.get("_elapsed"), "error": r.get("error")}
    return _j(out)


@mcp.tool()
def ae_info(project: str, details: bool = True, timeout: int = 180) -> str:
    """读取 AE 工程结构快照：合成、图层、效果、蒙版、文本、关键帧统计。"""
    import aebridge
    project = os.path.abspath(project)
    if not os.path.exists(project):
        return _j({"ok": False, "error": "工程不存在: %s" % project})
    task = {"ops": [{"op": "INFO", "params": {"details": bool(details)}}], "open": project}
    r = aebridge.run_task(task, timeout=timeout)
    res = (r.get("results") or [{}])[0]
    return _j({"ok": bool(r.get("ok")) and bool(res.get("ok")),
               "data": res.get("data"), "error": r.get("error") or res.get("error")})


@mcp.tool()
def ae_render(project: str, comp: str, output: str, template: str = "high_quality",
              resolution: str = "full", time_span: list = None, fps: float = None,
              crf: int = 18, timeout: int = 600) -> str:
    """O-01→O-04 端到端渲染导出并校验。

    output 后缀决定行为：.mp4 → ProRes 母版 + ffmpeg 转 H.264/AAC；.mov/.avi 直接母版；
    无后缀或目录 → 导出 PNG 序列到该目录。
    time_span: [start, end]（秒），None 为整段合成。
    """
    import ae
    project = os.path.abspath(project)
    if not os.path.exists(project):
        return _j({"ok": False, "error": "工程不存在: %s" % project})
    a = ae.AE(project=project, timeout=timeout)
    try:
        res = a.render(comp, output, template=template, resolution=resolution,
                       time_span=time_span, fps=fps, crf=crf, timeout=timeout)
        return _j(res)
    except Exception as e:
        return _j({"ok": False, "error": str(e), "results": a.last_results})


@mcp.tool()
def ae_verify(media: str, expect: dict = None) -> str:
    """校验媒体文件（ffprobe）：存在性/大小/时长/视频规格/音频流。

    expect 可含 width/height/fps/codec/min_duration/max_duration/has_audio。
    """
    import aecheck
    r = aecheck.verify_media(os.path.abspath(media), expect=expect or None)
    return _j(r)


@mcp.tool()
def ae_track(kind: str, frames_dir: str = "", params: dict = None) -> str:
    """跟踪/稳定数据计算（纯 Python/OpenCV，不启动 AE）。

    kind: point | flow | mask | stabilize | stabilize_correction | faces | planar
    frames_dir: 帧图目录（或视频文件，将自动抽帧）；params 为对应 aetrack 函数参数：
      point: {x, y, fps, times, size, search, update_template}
      flow: {x, y, win, ...}
      mask: {x, y, w, h, search}
      stabilize: {fps, times, smooth}
      faces: {fps, times, scale_factor, min_neighbors}
      planar: {roi: [x,y,w,h], times, feature}
    返回 {ok, kind, count, data, summary}。
    """
    import aetrack
    import aecheck
    params = dict(params or {})
    if not frames_dir:
        return _j({"ok": False, "error": "需要 frames_dir"})
    p = os.path.abspath(frames_dir)
    if os.path.isfile(p) and p.lower().endswith((".mp4", ".mov", ".avi", ".mkv")):
        import tempfile
        tmp = tempfile.mkdtemp(prefix="ae_mcp_frames_")
        frames = aecheck.extract_frames(p, out_dir=tmp, prefix="f")
    elif os.path.isdir(p):
        frames = sorted(glob.glob(os.path.join(p, "*.png")) + glob.glob(os.path.join(p, "*.jpg")))
    else:
        return _j({"ok": False, "error": "找不到帧目录或视频: %s" % p})
    if not frames:
        return _j({"ok": False, "error": "目录下没有帧图: %s" % p})
    try:
        if kind == "point":
            data = aetrack.track_point(frames, params.pop("x"), params.pop("y"), **params)
        elif kind == "flow":
            data = aetrack.track_flow(frames, params.pop("x"), params.pop("y"), **params)
        elif kind == "mask":
            data = aetrack.mask_track(frames, params.pop("x"), params.pop("y"),
                                      params.pop("w"), params.pop("h"), **params)
        elif kind == "stabilize":
            data = aetrack.stabilize(frames, **params)
        elif kind == "stabilize_correction":
            motion = params.pop("motion")
            data = aetrack.stabilize_correction(motion, **params)
        elif kind == "faces":
            data = aetrack.detect_faces(frames, **params)
        elif kind == "planar":
            data = aetrack.planar_track(frames, **params)
        else:
            return _j({"ok": False, "error": "未知 kind: %s" % kind})
    except Exception as e:
        return _j({"ok": False, "error": "%s: %s" % (type(e).__name__, e)})
    keys = ("x", "y", "rotation", "scale", "dx", "dy", "cx", "cy")
    keys = tuple(k for k in keys if data and k in data[0])
    return _j({"ok": True, "kind": kind, "count": len(data),
               "summary": aetrack.summarize(data, keys=keys) if keys else {"n": len(data)},
               "data": data})


@mcp.tool()
def ae_text_outlines(text: str, font: str = "yahei", size: int = 120, x: float = 0,
                     y: float = 300, align: str = "left", epsilon: float = 0.6,
                     tracking: float = 0, lines: list = None) -> str:
    """文字 → 轮廓（M-07 载荷）：返回 {contours:[{points, closed, mode}], bbox, ...}。"""
    import aemask
    try:
        out = aemask.text_outlines(text, font=font, size=size, x=x, y=y, align=align,
                                   epsilon=epsilon, tracking=tracking, lines=lines)
        return _j(out)
    except Exception as e:
        return _j({"ok": False, "error": "%s: %s" % (type(e).__name__, e)})


@mcp.tool()
def ae_auto_trace(image: str, x: float = 0, y: float = 0, scale: float = 1.0,
                  mode: str = "alpha", threshold: int = None, invert: bool = False,
                  min_area: float = 40, epsilon: float = 1.5, blur: int = None) -> str:
    """位图 → 轮廓（M-08 载荷）：按 alpha 或亮度追踪，返回 {contours, bbox, area_ratio}。"""
    import aemask
    try:
        out = aemask.auto_trace(os.path.abspath(image), x=x, y=y, scale=scale, mode=mode,
                                threshold=threshold, invert=invert, min_area=min_area,
                                epsilon=epsilon, blur=blur)
        return _j(out)
    except Exception as e:
        return _j({"ok": False, "error": "%s: %s" % (type(e).__name__, e)})


@mcp.tool()
def ae_flow(name: str = "all") -> str:
    """运行需求文档典型流程（真实 AE 端到端验收）：a/b/c/d/e/f 或 all。返回各流程 ok 与失败断言。"""
    import flows_ae
    which = None if name.strip().lower() in ("all", "") else [name.strip().lower()]
    try:
        rep = flows_ae.run_all(which)
        return _j(rep)
    except Exception as e:
        return _j({"ok": False, "error": "%s: %s" % (type(e).__name__, e)})


@mcp.tool()
def ae_smoke(do_render: bool = True) -> str:
    """运行 77 项操作全量冒烟（真实 AE，约 150 秒）。返回 covered/missing/failed 汇总。"""
    import smoke_ae
    try:
        rep = smoke_ae.main(do_render=do_render)
        return _j({"ok": rep.get("ok"), "covered": rep.get("covered"), "total": rep.get("total"),
                   "missing": rep.get("missing"), "failed": rep.get("failed"),
                   "elapsed": rep.get("elapsed")})
    except Exception as e:
        return _j({"ok": False, "error": "%s: %s" % (type(e).__name__, e)})


if __name__ == "__main__":
    mcp.run()
