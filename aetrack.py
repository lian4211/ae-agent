# -*- coding: utf-8 -*-
"""aetrack —— 跟踪数据计算（OpenCV，基于 AE 导出的帧序列或视频帧）。

背景：AE 22.0 在 -noui 批处理下无法驱动「点跟踪/变形稳定器/蒙版跟踪/人脸跟踪/3D 摄像机跟踪」
的界面分析按钮（脚本 API 不暴露 tracker）。本模块以「导出帧 → OpenCV 计算 → 写回 AE 关键帧」
的闭环替代，产出的 data 直接交给 ae.AE.apply_tracking / apply_stabilization /
apply_mask_track / apply_face_track / apply_camera_track（对应 R-06~R-10）：

  track_point(frames, x, y)            单点跟踪（模板匹配 TM_CCOEFF_NORMED）→ R-06
  track_flow(frames, x, y)             单点光流跟踪（Lucas-Kanade）→ R-06
  stabilize(frames)                    全局相似变换估计 → 运动量
  stabilize_correction(motion, center) 转成稳定修正量（位置/旋转/缩放）→ R-07
  mask_track(frames, x, y, w, h)       区域跟踪求逐帧位移 → R-08
  detect_faces(frames)                 Haar 人脸检测（带插值补帧）→ R-09
  planar_track(frames, roi)            平面特征跟踪（ORB + RANSAC 相似变换）→ R-10

frames 可以是图片路径列表、目录、或 numpy RGB 数组列表。
时间戳：默认按 fps 计算（第 i 帧 → i/fps），也可显式传 times 列表。
"""
import os
import math

import numpy as np
import cv2

from aecheck import load_frames as _load_frames


# --------------------------------------------------------------------------- 内部工具
def _frames(frames):
    if isinstance(frames, list) and frames and isinstance(frames[0], np.ndarray):
        return [f[:, :, :3] if f.ndim == 3 else cv2.cvtColor(f, cv2.COLOR_GRAY2RGB) for f in frames]
    return _load_frames(frames)


def _gray(img):
    return cv2.cvtColor(img[:, :, :3], cv2.COLOR_RGB2GRAY)


def _sample(out, times, fps, start_time):
    """跟踪全程完成后按 times（秒列表）抽取对应帧的结果；times=None 原样返回。

    逐帧跟踪保证模板/光流连续，抽帧只影响输出不影响的跟踪精度。
    """
    if times is None:
        return out
    res = []
    for t in times:
        k = int(round((float(t) - start_time) * fps))
        k = max(0, min(len(out) - 1, k))
        item = dict(out[k])
        item["time"] = round(float(t), 4)
        res.append(item)
    return res


def _times(n, fps, times, start_time):
    """兼容旧调用：仅计算时间轴（不做抽帧）。"""
    if times is not None:
        return [float(t) for t in times][:n]
    return [round(start_time + i / float(fps), 4) for i in range(n)]


def _r(v, nd=3):
    return round(float(v), nd)


# --------------------------------------------------------------------------- R-05 点跟踪
def track_point(frames, x, y, fps=30, start_time=0.0, times=None,
                size=21, search=31, update_template=False, min_score=0.3):
    """模板匹配跟踪单点。返回 [{time, x, y, score, ok}]（坐标为合成/图像像素坐标）。"""
    imgs = _frames(frames)
    ts = [round(start_time + i / float(fps), 4) for i in range(len(imgs))]
    half = int(size) // 2
    sh = int(search) // 2
    g0 = _gray(imgs[0])
    h, w = g0.shape
    x0, y0 = int(round(x)), int(round(y))
    x1, y1 = max(0, x0 - half), max(0, y0 - half)
    x2, y2 = min(w, x0 + half + 1), min(h, y0 + half + 1)
    tpl = g0[y1:y2, x1:x2].copy()
    th, tw = tpl.shape
    cx, cy = x0, y0
    out = [{"time": ts[0], "x": _r(cx, 2), "y": _r(cy, 2), "score": 1.0, "ok": True}]
    for i in range(1, len(imgs)):
        g = _gray(imgs[i])
        sx1 = max(0, int(round(cx)) - sh - tw // 2)
        sy1 = max(0, int(round(cy)) - sh - th // 2)
        sx2 = min(w, int(round(cx)) + sh + tw // 2 + 1)
        sy2 = min(h, int(round(cy)) + sh + th // 2 + 1)
        region = g[sy1:sy2, sx1:sx2]
        score, px, py = 0.0, 0.0, 0.0
        if region.shape[0] >= th and region.shape[1] >= tw:
            res = cv2.matchTemplate(region, tpl, cv2.TM_CCOEFF_NORMED)
            _minv, maxv, _minl, maxl = cv2.minMaxLoc(res)
            score = float(maxv)
            px = sx1 + maxl[0] + tw / 2.0
            py = sy1 + maxl[1] + th / 2.0
        ok = score >= min_score
        if ok:
            cx, cy = px, py
            if update_template:
                nx1, ny1 = int(round(cx)) - tw // 2, int(round(cy)) - th // 2
                if nx1 >= 0 and ny1 >= 0 and nx1 + tw <= w and ny1 + th <= h:
                    tpl = g[ny1:ny1 + th, nx1:nx1 + tw].copy()
        out.append({"time": ts[i], "x": _r(cx, 2), "y": _r(cy, 2), "score": _r(score, 4), "ok": bool(ok)})
    return _sample(out, times, fps, start_time)


def track_flow(frames, x, y, fps=30, start_time=0.0, times=None, win=21, max_level=3,
               min_score=0.2):
    """Lucas-Kanade 光流单点跟踪。返回 [{time, x, y, score, ok}]。

    score = 1/(1+LK 误差)，默认 0.2 对应 LK 误差 < 4；适合有纹理特征的目标
    （纯色无纹理目标请用 track_point 模板匹配）。
    """
    imgs = _frames(frames)
    ts = [round(start_time + i / float(fps), 4) for i in range(len(imgs))]
    prev = _gray(imgs[0])
    p = np.array([[[float(x), float(y)]]], dtype=np.float32)
    out = [{"time": ts[0], "x": _r(x, 2), "y": _r(y, 2), "score": 1.0, "ok": True}]
    lk = dict(winSize=(win, win), maxLevel=max_level,
              criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 30, 0.01))
    for i in range(1, len(imgs)):
        cur = _gray(imgs[i])
        p1, st, err = cv2.calcOpticalFlowPyrLK(prev, cur, p, None, **lk)
        if p1 is None or st is None or st[0][0] == 0:
            out.append({"time": ts[i], "x": _r(p[0][0][0], 2), "y": _r(p[0][0][1], 2), "score": 0.0, "ok": False})
        else:
            p = p1
            sc = 1.0 / (1.0 + float(err[0][0]))
            out.append({"time": ts[i], "x": _r(p[0][0][0], 2), "y": _r(p[0][0][1], 2),
                        "score": _r(sc, 4), "ok": bool(sc >= min_score)})
        prev = cur
    return _sample(out, times, fps, start_time)


# --------------------------------------------------------------------------- R-07 稳定
def _estimate_similarity(gray_ref, gray_cur):
    """估计 ref→cur 的相似变换（旋转+等比缩放+平移）。返回 (M 2x3, inliers) 或 (None, 0)。"""
    p0 = cv2.goodFeaturesToTrack(gray_ref, maxCorners=400, qualityLevel=0.01, minDistance=8, blockSize=7)
    if p0 is None or len(p0) < 6:
        return None, 0
    lk = dict(winSize=(21, 21), maxLevel=3,
              criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 30, 0.01))
    p1, st, _err = cv2.calcOpticalFlowPyrLK(gray_ref, gray_cur, p0, None, **lk)
    if p1 is None or st is None:
        return None, 0
    good = st.reshape(-1) == 1
    a = p0.reshape(-1, 2)[good]
    b = p1.reshape(-1, 2)[good]
    if len(a) < 4:
        return None, 0
    M, inl = cv2.estimateAffinePartial2D(a, b, method=cv2.RANSAC, ransacReprojThreshold=2.5)
    if M is None:
        return None, 0
    return M, int(inl.sum()) if inl is not None else len(a)


def stabilize(frames, fps=30, start_time=0.0, times=None, ref_index=0, smooth=0):
    """估计逐帧全局运动（相对参考帧）。

    返回 [{time, dx, dy, rotation(顺时针为正，度), scale, inliers}]：
      dx/dy 为特征点整体位移，rotation 为内容旋转角（度，屏幕顺时针为正），scale 为内容缩放比。
    smooth>0 时对位移/旋转/缩放做滑动平均（窗口 = 2*smooth+1），减少抖动误判。
    """
    imgs = _frames(frames)
    ts = [round(start_time + i / float(fps), 4) for i in range(len(imgs))]
    grays = [_gray(im) for im in imgs]
    ref = grays[min(ref_index, len(grays) - 1)]
    h, w = ref.shape
    cx, cy = w / 2.0, h / 2.0
    motion = [{"time": ts[ref_index] if ref_index < len(ts) else ts[0], "dx": 0.0, "dy": 0.0,
               "rotation": 0.0, "scale": 1.0, "inliers": 0}]
    # 以参考帧为基准，其余帧按索引顺序（ref 之前的帧反向计算）
    rows = []
    for i in range(len(grays)):
        if i == ref_index:
            rows.append((i, {"dx": 0.0, "dy": 0.0, "rotation": 0.0, "scale": 1.0, "inliers": 0}))
            continue
        M, inl = _estimate_similarity(ref, grays[i])
        if M is None:
            rows.append((i, None))
            continue
        a, b = float(M[0, 0]), float(M[0, 1])
        scale = math.sqrt(a * a + b * b)
        # 屏幕坐标 y 向下：顺时针旋转 θ 时 b = -sinθ，故取 atan2(-b, a) 使 rotation 为「顺时针为正」（与 AE 一致）
        rot = math.degrees(math.atan2(-b, a))
        # 画面中心 (cx,cy) 的位移
        nx = M[0, 0] * cx + M[0, 1] * cy + M[0, 2]
        ny = M[1, 0] * cx + M[1, 1] * cy + M[1, 2]
        rows.append((i, {"dx": _r(nx - cx, 3), "dy": _r(ny - cy, 3),
                         "rotation": _r(rot, 3), "scale": _r(scale, 5), "inliers": inl}))
    # 缺失帧用前值填补
    filled = []
    last = {"dx": 0.0, "dy": 0.0, "rotation": 0.0, "scale": 1.0, "inliers": 0}
    for i, d in rows:
        if d is not None:
            last = d
        filled.append({"time": ts[i], "dx": _r(last["dx"], 3), "dy": _r(last["dy"], 3),
                       "rotation": _r(last["rotation"], 3), "scale": _r(last["scale"], 5),
                       "inliers": last["inliers"]})
    if smooth and smooth > 0:
        filled = _smooth_motion(filled, smooth)
    return _sample(filled, times, fps, start_time)


def _smooth_motion(motion, win):
    n = len(motion)
    out = []
    for i in range(n):
        lo, hi = max(0, i - win), min(n, i + win + 1)
        seg = motion[lo:hi]
        out.append({
            "time": motion[i]["time"],
            "dx": _r(np.mean([s["dx"] for s in seg]), 3),
            "dy": _r(np.mean([s["dy"] for s in seg]), 3),
            "rotation": _r(np.mean([s["rotation"] for s in seg]), 3),
            "scale": _r(np.mean([s["scale"] for s in seg]), 5),
            "inliers": motion[i].get("inliers", 0),
        })
    return out


def stabilize_correction(motion, center=None, width=None, height=None, base_scale=1.0,
                         apply_rotation=True, apply_scale=True):
    """把 stabilize 的运动量转成 R-07 需要的修正量（图层变换关键帧值）。

    center 缺省用 width/height 推算；位置关键帧 = center + (-dx, -dy)；
    旋转 = -rotation；缩放 = base_scale / scale（clamp 到 0.5~2 防止异常）。
    """
    if center is None:
        if width is None or height is None:
            raise ValueError("stabilize_correction 需要 center 或 width/height")
        center = (width / 2.0, height / 2.0)
    cx, cy = float(center[0]), float(center[1])
    out = []
    for m in motion:
        s = float(m.get("scale", 1.0)) or 1.0
        s = max(0.5, min(2.0, s))
        row = {"time": m["time"], "x": _r(cx - m.get("dx", 0.0), 2), "y": _r(cy - m.get("dy", 0.0), 2)}
        if apply_rotation:
            row["rotation"] = _r(-m.get("rotation", 0.0), 3)
        if apply_scale:
            row["scale"] = _r(base_scale / s, 5)
        out.append(row)
    return out


# --------------------------------------------------------------------------- R-08 蒙版跟踪
def mask_track(frames, x, y, w, h, fps=30, start_time=0.0, times=None, search=40,
               update_template=False, min_score=0.3):
    """跟踪矩形区域（x,y 为中心，w,h 为尺寸），返回逐帧相对首帧位移 [{time, dx, dy, score, ok}]。"""
    imgs = _frames(frames)
    ts = [round(start_time + i / float(fps), 4) for i in range(len(imgs))]
    half_w, half_h = int(w) // 2, int(h) // 2
    cx0, cy0 = int(round(x)), int(round(y))
    x1, y1 = max(0, cx0 - half_w), max(0, cy0 - half_h)
    x2, y2 = min(imgs[0].shape[1], cx0 + half_w + 1), min(imgs[0].shape[0], cy0 + half_h + 1)
    tpl = _gray(imgs[0])[y1:y2, x1:x2].copy()
    th, tw = tpl.shape
    cx, cy = float(cx0), float(cy0)
    out = [{"time": ts[0], "dx": 0.0, "dy": 0.0, "score": 1.0, "ok": True}]
    for i in range(1, len(imgs)):
        g = _gray(imgs[i])
        H, W = g.shape
        sh = int(search)
        sx1 = max(0, int(round(cx)) - half_w - sh)
        sy1 = max(0, int(round(cy)) - half_h - sh)
        sx2 = min(W, int(round(cx)) + half_w + sh + 1)
        sy2 = min(H, int(round(cy)) + half_h + sh + 1)
        region = g[sy1:sy2, sx1:sx2]
        score, px, py = 0.0, cx, cy
        if region.shape[0] >= th and region.shape[1] >= tw:
            res = cv2.matchTemplate(region, tpl, cv2.TM_CCOEFF_NORMED)
            _minv, maxv, _minl, maxl = cv2.minMaxLoc(res)
            score = float(maxv)
            px = sx1 + maxl[0] + tw / 2.0
            py = sy1 + maxl[1] + th / 2.0
        ok = score >= min_score
        if ok:
            cx, cy = px, py
            if update_template:
                nx1, ny1 = int(round(cx)) - tw // 2, int(round(cy)) - th // 2
                if nx1 >= 0 and ny1 >= 0 and nx1 + tw <= W and ny1 + th <= H:
                    tpl = g[ny1:ny1 + th, nx1:nx1 + tw].copy()
        out.append({"time": ts[i], "dx": _r(cx - cx0, 2), "dy": _r(cy - cy0, 2),
                    "score": _r(score, 4), "ok": bool(ok)})
    return _sample(out, times, fps, start_time)


# --------------------------------------------------------------------------- R-09 人脸跟踪
def _default_cascade():
    cand = os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml")
    if not os.path.isfile(cand):
        raise FileNotFoundError("找不到 Haar 人脸级联: %s" % cand)
    return cv2.CascadeClassifier(cand)


def detect_faces(frames, fps=30, start_time=0.0, times=None, cascade=None,
                 scale_factor=1.05, min_neighbors=4, min_size=(24, 24), max_side=640,
                 fill_gaps=True):
    """Haar 人脸检测（逐帧最大人脸），缺失帧线性插值补齐。

    返回 [{time, x, y, width, height, cx, cy, faces, detected}]；x,y 为外接框左上角。
    """
    imgs = _frames(frames)
    ts = [round(start_time + i / float(fps), 4) for i in range(len(imgs))]
    cas = cascade or _default_cascade()
    if isinstance(cas, str):
        cas = cv2.CascadeClassifier(cas)
    raw = []
    for im in imgs:
        g = _gray(im)
        H, W = g.shape
        sc = 1.0
        if max(H, W) > max_side:
            sc = float(max_side) / max(H, W)
            g = cv2.resize(g, (int(W * sc), int(H * sc)))
        g = cv2.equalizeHist(g)
        ms = (max(8, int(min_size[0] * sc)), max(8, int(min_size[1] * sc)))
        rects = cas.detectMultiScale(g, scaleFactor=scale_factor, minNeighbors=min_neighbors,
                                     minSize=ms)
        best = None
        if len(rects) > 0:
            rects = sorted(rects, key=lambda r: r[2] * r[3], reverse=True)
            rx, ry, rw, rh = [float(v) / sc for v in rects[0]]
            best = {"x": rx, "y": ry, "width": rw, "height": rh, "cx": rx + rw / 2.0, "cy": ry + rh / 2.0}
        raw.append({"best": best, "faces": int(len(rects))})
    valid = [i for i, r in enumerate(raw) if r["best"] is not None]
    if not valid:
        raise ValueError("未检测到人脸（共 %d 帧）" % len(raw))
    out = []
    for i, r in enumerate(raw):
        b = r["best"]
        detected = b is not None
        if b is None:
            if not fill_gaps:
                continue
            prev_i = max([v for v in valid if v < i], default=None)
            next_i = min([v for v in valid if v > i], default=None)
            if prev_i is None:
                b = dict(raw[next_i]["best"])
            elif next_i is None:
                b = dict(raw[prev_i]["best"])
            else:
                a, c = raw[prev_i]["best"], raw[next_i]["best"]
                k = float(i - prev_i) / float(next_i - prev_i)
                b = {key: a[key] + (c[key] - a[key]) * k for key in ("x", "y", "width", "height", "cx", "cy")}
        out.append({"time": ts[i], "x": _r(b["x"], 2), "y": _r(b["y"], 2),
                    "width": _r(b["width"], 2), "height": _r(b["height"], 2),
                    "cx": _r(b["cx"], 2), "cy": _r(b["cy"], 2),
                    "faces": r["faces"], "detected": detected})
    return _sample(out, times, fps, start_time)


# --------------------------------------------------------------------------- R-10 平面跟踪
def planar_track(frames, roi=None, fps=30, start_time=0.0, times=None, max_features=800,
                 min_matches=8, ref_index=0, feature="orb"):
    """平面特征跟踪：在 roi=(x,y,w,h) 内提取特征，逐帧匹配估计相似变换。

    返回 [{time, x, y, rotation, scale, matches, ok}]：
      x,y 为 roi 中心在当帧的位置；rotation 为旋转角（度）；scale 为相对首帧缩放。
    """
    imgs = _frames(frames)
    ts = [round(start_time + i / float(fps), 4) for i in range(len(imgs))]
    grays = [_gray(im) for im in imgs]
    H, W = grays[0].shape
    if roi is None:
        roi = (int(W * 0.2), int(H * 0.2), int(W * 0.6), int(H * 0.6))
    rx, ry, rw, rh = [int(v) for v in roi]
    rcx, rcy = rx + rw / 2.0, ry + rh / 2.0
    mask = np.zeros((H, W), dtype=np.uint8)
    mask[max(0, ry):min(H, ry + rh), max(0, rx):min(W, rx + rw)] = 255

    if feature == "sift" and hasattr(cv2, "SIFT_create"):
        det = cv2.SIFT_create(nfeatures=max_features)
        norm = cv2.NORM_L2
    else:
        det = cv2.ORB_create(nfeatures=max_features)
        norm = cv2.NORM_HAMMING
    kp0, des0 = det.detectAndCompute(grays[ref_index], mask)
    if des0 is None or len(kp0) < 4:
        raise ValueError("ROI 内特征点不足（%d 个），请换纹理更丰富的区域" % (0 if des0 is None else len(kp0)))
    pts0 = np.float32([k.pt for k in kp0])
    bf = cv2.BFMatcher(norm, crossCheck=True)

    def _one(idx):
        kp, des = det.detectAndCompute(grays[idx], None)
        if des is None or len(kp) < 4:
            return None
        matches = bf.match(des0, des)
        if len(matches) < min_matches:
            return None
        matches = sorted(matches, key=lambda m: m.distance)[:max_features]
        a = np.float32([pts0[m.queryIdx] for m in matches])
        b = np.float32([kp[m.trainIdx].pt for m in matches])
        M, inl = cv2.estimateAffinePartial2D(a, b, method=cv2.RANSAC, ransacReprojThreshold=3.0)
        if M is None:
            return None
        s = math.sqrt(float(M[0, 0]) ** 2 + float(M[0, 1]) ** 2)
        rot = math.degrees(math.atan2(-float(M[0, 1]), float(M[0, 0])))
        nx = float(M[0, 0]) * rcx + float(M[0, 1]) * rcy + float(M[0, 2])
        ny = float(M[1, 0]) * rcx + float(M[1, 1]) * rcy + float(M[1, 2])
        return {"time": ts[idx], "x": _r(nx, 2), "y": _r(ny, 2), "rotation": _r(rot, 3),
                "scale": _r(s, 5), "matches": int(inl.sum()) if inl is not None else len(matches), "ok": True}

    rows = {}
    for i in range(len(grays)):
        if i == ref_index:
            rows[i] = {"time": ts[i], "x": _r(rcx, 2), "y": _r(rcy, 2), "rotation": 0.0,
                       "scale": 1.0, "matches": len(kp0), "ok": True}
        else:
            rows[i] = _one(i)
    out = []
    last = rows[ref_index]
    for i in range(len(grays)):
        if rows[i] is None:
            d = dict(last)
            d.update({"time": ts[i], "matches": 0, "ok": False})
            out.append(d)
        else:
            last = rows[i]
            out.append(dict(last))
    return _sample(out, times, fps, start_time)


# --------------------------------------------------------------------------- 摘要
def summarize(data, keys=("x", "y", "rotation", "scale")):
    """跟踪数据摘要：各维度范围/均值/最大单步变化，以及失败帧数。"""
    n = len(data)
    res = {"n": n, "failed": sum(1 for d in data if d.get("ok") is False)}
    for k in keys:
        vals = [float(d[k]) for d in data if d.get(k) is not None]
        if not vals:
            continue
        steps = [abs(vals[i] - vals[i - 1]) for i in range(1, len(vals))]
        res[k] = {"min": _r(min(vals), 3), "max": _r(max(vals), 3),
                  "mean": _r(sum(vals) / len(vals), 3), "span": _r(max(vals) - min(vals), 3),
                  "max_step": _r(max(steps), 3) if steps else 0.0}
    return res
