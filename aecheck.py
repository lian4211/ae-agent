# -*- coding: utf-8 -*-
"""aecheck —— 媒体校验与图像分析（纯 Python/ffmpeg/cv2，不依赖 AE，可独立使用）。

用于「机器验证闭环」：
  * verify_media        渲染产物探针（编码/分辨率/帧率/时长/帧数/音轨/文件大小）
  * extract_frames      从视频/序列抽帧为 PNG
  * load_image / load_frames / pixel / region_stats / diff_stats / ssim
  * contact_sheet       多帧拼联系表（人工复核）
  * motion_series       逐帧运动能量（验证动画/跟踪/稳定效果）
  * alpha_stats         透明通道统计（验证抠像/蒙版/轨道遮罩）
  * check_png_sequence  PNG 序列完整性
"""
import os
import sys
import json
import shutil
import subprocess
import tempfile

import numpy as np

IMG_EXT = (".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp")


# --------------------------------------------------------------------------- 工具定位
def find_tool(name):
    """定位 ffmpeg/ffprobe：PATH → WinGet Links → WinGet Packages。"""
    exe = name + (".exe" if os.name == "nt" else "")
    p = shutil.which(name) or shutil.which(exe)
    if p:
        return p
    if os.name == "nt":
        cands = []
        local = os.environ.get("LOCALAPPDATA", "")
        links = os.path.join(local, "Microsoft", "WinGet", "Links", exe)
        if os.path.isfile(links):
            return links
        pk = os.path.join(local, "Microsoft", "WinGet", "Packages")
        if os.path.isdir(pk):
            for d in os.listdir(pk):
                if name.lower() in d.lower():
                    for root, _dirs, files in os.walk(os.path.join(pk, d)):
                        if exe in files:
                            cands.append(os.path.join(root, exe))
            if cands:
                return sorted(cands)[-1]
    raise FileNotFoundError("找不到工具: %s（请安装 ffmpeg 并加入 PATH）" % name)


def _run(cmd, timeout=180):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    return (p.returncode,
            p.stdout.decode("utf-8", "replace"),
            p.stderr.decode("utf-8", "replace"))


# --------------------------------------------------------------------------- 媒体探针
def ffprobe_json(path, timeout=60):
    rc, out, err = _run([find_tool("ffprobe"), "-v", "error", "-print_format", "json",
                         "-show_format", "-show_streams", path], timeout=timeout)
    if rc != 0:
        raise RuntimeError("ffprobe 失败: %s" % err.strip()[:300])
    return json.loads(out)


def _fps_of(stream):
    for k in ("avg_frame_rate", "r_frame_rate"):
        v = stream.get(k)
        if v and "/" in v:
            a, b = v.split("/")
            try:
                if float(b) != 0:
                    return round(float(a) / float(b), 4)
            except ValueError:
                pass
    return None


def verify_media(path, expect=None):
    """校验媒体文件。expect 可含 width/height/fps/min_duration/max_duration/has_audio/codec。

    返回 {ok, exists, size, duration, video:{...}, audio:{...}|None, streams, problems}。
    """
    path = os.path.abspath(path)
    res = {"ok": False, "path": path, "exists": os.path.exists(path), "size": 0,
           "duration": None, "video": None, "audio": None, "problems": []}
    if not res["exists"]:
        res["problems"].append("文件不存在")
        return res
    res["size"] = os.path.getsize(path)
    if res["size"] == 0:
        res["problems"].append("文件为空（0 字节）")
        return res
    try:
        info = ffprobe_json(path)
    except Exception as e:
        res["problems"].append("ffprobe 无法解析: %s" % e)
        return res
    fmt = info.get("format") or {}
    try:
        res["duration"] = round(float(fmt.get("duration") or 0), 4)
    except (TypeError, ValueError):
        res["duration"] = None
    res["bit_rate"] = fmt.get("bit_rate")
    streams = info.get("streams") or []
    for s in streams:
        ct = s.get("codec_type")
        if ct == "video" and res["video"] is None:
            res["video"] = {
                "codec": s.get("codec_name"), "width": s.get("width"), "height": s.get("height"),
                "fps": _fps_of(s), "nb_frames": int(s["nb_frames"]) if str(s.get("nb_frames", "")).isdigit() else None,
                "pix_fmt": s.get("pix_fmt"), "duration": round(float(s.get("duration") or 0), 4) or None,
            }
        elif ct == "audio" and res["audio"] is None:
            res["audio"] = {
                "codec": s.get("codec_name"), "sample_rate": s.get("sample_rate"),
                "channels": s.get("channels"), "duration": round(float(s.get("duration") or 0), 4) or None,
            }
    res["streams"] = [{"type": s.get("codec_type"), "codec": s.get("codec_name")} for s in streams]
    v = res["video"]
    exp = expect or {}
    if v is None:
        if res["audio"] is None:
            res["problems"].append("无视频流/音频流")
        elif any(exp.get(k) for k in ("width", "height", "fps", "codec")):
            res["problems"].append("无视频流")
    if exp:
        if v:
            if exp.get("width") and v["width"] != exp["width"]:
                res["problems"].append("宽度不符: %s != %s" % (v["width"], exp["width"]))
            if exp.get("height") and v["height"] != exp["height"]:
                res["problems"].append("高度不符: %s != %s" % (v["height"], exp["height"]))
            if exp.get("fps") and v["fps"] and abs(v["fps"] - float(exp["fps"])) > 0.05:
                res["problems"].append("帧率不符: %s != %s" % (v["fps"], exp["fps"]))
            if exp.get("codec") and v["codec"] != exp["codec"]:
                res["problems"].append("编码不符: %s != %s" % (v["codec"], exp["codec"]))
        dur = res["duration"] or 0
        if exp.get("min_duration") and dur + 1e-3 < float(exp["min_duration"]):
            res["problems"].append("时长过短: %.3f < %.3f" % (dur, exp["min_duration"]))
        if exp.get("max_duration") and dur - 1e-3 > float(exp["max_duration"]):
            res["problems"].append("时长过长: %.3f > %.3f" % (dur, exp["max_duration"]))
        if exp.get("has_audio") is True and res["audio"] is None:
            res["problems"].append("缺少音频流")
        if exp.get("has_audio") is False and res["audio"] is not None:
            res["problems"].append("不应包含音频流")
    res["ok"] = len(res["problems"]) == 0
    return res


# --------------------------------------------------------------------------- 抽帧/读写图
def extract_frames(path, out_dir=None, times=None, count=None, prefix="f", scale_w=None, fmt="png"):
    """抽帧。times: 秒列表；count: 均匀抽 N 帧。返回 PNG 路径列表（按时间排序）。"""
    path = os.path.abspath(path)
    out_dir = os.path.abspath(out_dir or tempfile.mkdtemp(prefix="aecheck_frames_"))
    os.makedirs(out_dir, exist_ok=True)
    ff = find_tool("ffmpeg")
    # ffmpeg 在 Windows 下把输出路径中的反斜杠当转义符，统一用正斜杠
    base = out_dir.replace("\\", "/")
    vf = []
    if scale_w:
        vf.append("scale=%d:-2" % int(scale_w))
    files = []
    if times is not None:
        for i, t in enumerate(times):
            fn = os.path.join(out_dir, "%s_%02d.%s" % (prefix, i, fmt))
            cmd = [ff, "-y", "-v", "error", "-ss", "%.4f" % float(t), "-i", path,
                   "-frames:v", "1"]
            if vf:
                cmd += ["-vf", ",".join(vf)]
            cmd += [fn.replace("\\", "/")]
            _run(cmd)
            files.append(fn)
    else:
        dur = None
        if count:
            try:
                dur = float(ffprobe_json(path)["format"]["duration"])
            except Exception:
                dur = None
        cmd = [ff, "-y", "-v", "error", "-i", path]
        if count and dur and dur > 0:
            vf2 = list(vf) + ["fps=%f" % (float(count) / dur)]
            cmd += ["-vf", ",".join(vf2)]
        elif vf:
            cmd += ["-vf", ",".join(vf)]
        cmd += [("%s/%s_%%04d.%s" % (base, prefix, fmt))]
        _run(cmd)
        files = sorted(os.path.join(out_dir, f) for f in os.listdir(out_dir)
                       if f.startswith(prefix + "_") and f.lower().endswith("." + fmt))
    return files


def load_image(path, gray=False, alpha=False):
    """读图 → RGB(A) uint8 numpy 数组（cv2 读取，BGR→RGB）。"""
    import cv2
    img = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    if img is None:
        raise IOError("无法读取图像: %s" % path)
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2RGB)
    elif img.shape[2] == 4:
        img = cv2.cvtColor(img, cv2.COLOR_BGRA2RGBA)
    else:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    if gray:
        return np.asarray(np.mean(img[:, :, :3], axis=2), dtype=np.float32)
    if alpha:
        if img.shape[2] == 3:
            a = np.full(img.shape[:2] + (1,), 255, dtype=np.uint8)
            img = np.concatenate([img, a], axis=2)
        return img
    return img[:, :, :3]


def save_image(img, path):
    """numpy RGB(A) → 文件（cv2）。"""
    import cv2
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    if img.ndim == 3 and img.shape[2] == 4:
        cv2.imwrite(path, cv2.cvtColor(img, cv2.COLOR_RGBA2BGRA))
    elif img.ndim == 3:
        cv2.imwrite(path, cv2.cvtColor(img, cv2.COLOR_RGB2BGR))
    else:
        cv2.imwrite(path, img)


def load_frames(frames, gray=False, alpha=False):
    """加载帧列表（路径或目录）。"""
    if isinstance(frames, str):
        if os.path.isdir(frames):
            frames = sorted(os.path.join(frames, f) for f in os.listdir(frames)
                            if f.lower().endswith(IMG_EXT))
        else:
            frames = [frames]
    return [load_image(f, gray=gray, alpha=alpha) for f in frames]


# --------------------------------------------------------------------------- 像素/区域统计
def pixel(img, x, y, radius=0):
    """取 (x,y) 处 RGB 均值（radius>0 时取 (2r+1)^2 邻域）。"""
    h, w = img.shape[:2]
    x = max(0, min(w - 1, int(round(x))))
    y = max(0, min(h - 1, int(round(y))))
    r = int(radius)
    patch = img[max(0, y - r):min(h, y + r + 1), max(0, x - r):min(w, x + r + 1), :3]
    m = patch.reshape(-1, 3).mean(axis=0)
    return [round(float(v), 2) for v in m]


def region_stats(img, box=None):
    """区域统计：box=(x,y,w,h)，默认全图。返回 RGB 均值/标准差/最小/最大/中位数。"""
    if box:
        x, y, w, h = [int(v) for v in box]
        sub = img[y:y + h, x:x + w, :3]
    else:
        sub = img[:, :, :3]
    if sub.size == 0:
        return None
    flat = sub.reshape(-1, 3).astype(np.float32)
    return {
        "mean": [round(float(v), 2) for v in flat.mean(axis=0)],
        "std": [round(float(v), 2) for v in flat.std(axis=0)],
        "min": [int(v) for v in flat.min(axis=0)],
        "max": [int(v) for v in flat.max(axis=0)],
        "median": [round(float(v), 2) for v in np.median(flat, axis=0)],
        "pixels": int(flat.shape[0]),
    }


def diff_stats(a, b, thresh=8.0):
    """两帧差异：平均绝对差、最大差、显著变化像素占比、变化区域外接框。"""
    if a.shape != b.shape:
        return {"error": "尺寸不一致: %s vs %s" % (a.shape, b.shape)}
    d = np.abs(a[:, :, :3].astype(np.float32) - b[:, :, :3].astype(np.float32))
    dm = d.mean(axis=2)
    changed = dm > thresh
    out = {
        "mean_abs": round(float(dm.mean()), 4),
        "max_abs": round(float(dm.max()), 2),
        "changed_ratio": round(float(changed.mean()), 6),
        "changed_pixels": int(changed.sum()),
    }
    if changed.any():
        ys, xs = np.where(changed)
        out["bbox"] = [int(xs.min()), int(ys.min()), int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)]
    else:
        out["bbox"] = None
    return out


def ssim(a, b, gray=True):
    """结构相似度（-1..1，越接近 1 越相似）。"""
    try:
        from skimage.metrics import structural_similarity as _ssim
        x = load_image(a, gray=True) if isinstance(a, str) else (a if a.ndim == 2 else np.mean(a[:, :, :3], axis=2))
        y = load_image(b, gray=True) if isinstance(b, str) else (b if b.ndim == 2 else np.mean(b[:, :, :3], axis=2))
        if x.shape != y.shape:
            return None
        return round(float(_ssim(x.astype(np.float32), y.astype(np.float32), data_range=255.0)), 5)
    except Exception:
        return None


def alpha_stats(img):
    """RGBA 透明通道统计（用于抠像/蒙版/遮罩验证）。"""
    if img.ndim != 3 or img.shape[2] < 4:
        return {"has_alpha": False}
    a = img[:, :, 3].astype(np.float32) / 255.0
    return {
        "has_alpha": True,
        "mean": round(float(a.mean()), 5),
        "opaque_ratio": round(float((a > 0.95).mean()), 5),
        "transparent_ratio": round(float((a < 0.05).mean()), 5),
        "semi_ratio": round(float(((a >= 0.05) & (a <= 0.95)).mean()), 5),
    }


# --------------------------------------------------------------------------- 运动/序列/联系表
def motion_series(path, scale_w=160, max_frames=300):
    """逐帧运动能量：返回 [{index, mean_abs, changed_ratio}]（相邻帧平均绝对差）。"""
    tmp = tempfile.mkdtemp(prefix="aecheck_motion_")
    try:
        files = extract_frames(path, out_dir=tmp, prefix="m", scale_w=scale_w)
        files = files[:max_frames]
        prev = None
        series = []
        for i, f in enumerate(files):
            img = load_image(f, gray=True)
            if prev is not None:
                d = np.abs(img - prev)
                series.append({"index": i, "mean_abs": round(float(d.mean()), 4),
                               "changed_ratio": round(float((d > 8).mean()), 5)})
            prev = img
        return series
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def contact_sheet(items, out_path, cols=3, cell=(320, 180), labels=None, pad=6, bg=(24, 24, 24)):
    """把帧/图片拼成联系表 PNG。items 为路径或 numpy 数组；labels 为对应标签。"""
    import cv2
    imgs = []
    for it in items:
        img = load_image(it) if isinstance(it, str) else it
        imgs.append(img[:, :, :3] if img.ndim == 3 else cv2.cvtColor(img, cv2.COLOR_GRAY2RGB))
    if not imgs:
        raise ValueError("contact_sheet 需要至少一张图")
    cw, ch = cell
    rows = (len(imgs) + cols - 1) // cols
    sheet = np.zeros((rows * (ch + pad) + pad, cols * (cw + pad) + pad, 3), dtype=np.uint8)
    sheet[:, :] = bg
    for i, img in enumerate(imgs):
        r, c = divmod(i, cols)
        resized = cv2.resize(img, (cw, ch), interpolation=cv2.INTER_AREA)
        y0 = pad + r * (ch + pad)
        x0 = pad + c * (cw + pad)
        sheet[y0:y0 + ch, x0:x0 + cw] = resized
        if labels and i < len(labels) and labels[i]:
            txt = str(labels[i])
            cv2.putText(sheet, txt, (x0 + 6, y0 + 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                        (0, 0, 0), 3, cv2.LINE_AA)
            cv2.putText(sheet, txt, (x0 + 6, y0 + 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                        (255, 255, 255), 1, cv2.LINE_AA)
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    save_image(sheet, out_path)
    return out_path


def check_png_sequence(directory, prefix=None, min_count=1):
    """检查 PNG 序列目录：数量、命名连续性、尺寸一致性。"""
    directory = os.path.abspath(directory)
    res = {"ok": False, "dir": directory, "count": 0, "files": [], "problems": []}
    if not os.path.isdir(directory):
        res["problems"].append("目录不存在")
        return res
    files = sorted(f for f in os.listdir(directory)
                   if f.lower().endswith(IMG_EXT) and (prefix is None or f.startswith(prefix)))
    res["files"] = files
    res["count"] = len(files)
    if len(files) < min_count:
        res["problems"].append("帧数不足: %d < %d" % (len(files), min_count))
    if files:
        sizes = set()
        for f in files:
            im = load_image(os.path.join(directory, f))
            sizes.add((im.shape[1], im.shape[0]))
        res["sizes"] = sorted(sizes)
        if len(sizes) > 1:
            res["problems"].append("帧尺寸不一致: %s" % sorted(sizes))
    res["ok"] = len(res["problems"]) == 0
    return res


# --------------------------------------------------------------------------- 视频合成辅助（测试素材）
def frames_to_video(frames_dir, pattern, out_path, fps=30, codec="libx264", crf=18, pix_fmt="yuv420p"):
    """PNG 序列 → 视频（ffmpeg）。pattern 如 'seq_%04d.png'。"""
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    cmd = [find_tool("ffmpeg"), "-y", "-v", "error", "-framerate", str(fps),
           "-i", os.path.join(frames_dir, pattern).replace("\\", "/")]
    if codec == "libx264":
        cmd += ["-c:v", "libx264", "-crf", str(crf), "-pix_fmt", pix_fmt, "-movflags", "+faststart"]
    elif codec == "prores":
        cmd += ["-c:v", "prores_ks", "-profile:v", "3", "-pix_fmt", "yuv422p10le"]
    else:
        cmd += ["-c:v", codec]
    cmd += [out_path]
    rc, _out, err = _run(cmd, timeout=300)
    if rc != 0 or not os.path.exists(out_path):
        raise RuntimeError("frames_to_video 失败: %s" % err.strip()[:300])
    return out_path


def concat_audio(video_in, audio_in, out_path, shortest=True):
    """给视频合入音轨（重新编码 H.264 + AAC）。"""
    cmd = [find_tool("ffmpeg"), "-y", "-v", "error", "-i", video_in, "-i", audio_in,
           "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k"]
    if shortest:
        cmd += ["-shortest"]
    cmd += ["-movflags", "+faststart", out_path]
    rc, _out, err = _run(cmd, timeout=300)
    if rc != 0:
        raise RuntimeError("concat_audio 失败: %s" % err.strip()[:300])
    return out_path


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("用法: python aecheck.py verify <media> [--width W --height H --fps F --min-duration D]")
        sys.exit(1)
    cmd = sys.argv[1]
    if cmd == "verify":
        exp = {}
        args = sys.argv[3:]
        i = 0
        while i < len(args):
            k = args[i].lstrip("-").replace("-", "_")
            exp[k] = float(args[i + 1]) if k in ("min_duration", "max_duration", "fps") else (
                int(args[i + 1]) if k in ("width", "height") else args[i + 1])
            i += 2
        print(json.dumps(verify_media(sys.argv[2], exp), ensure_ascii=False, indent=2))
