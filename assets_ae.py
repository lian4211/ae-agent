# -*- coding: utf-8 -*-
"""assets_ae —— 生成可复现的合成测试素材（不依赖 AE，纯 numpy/cv2/ffmpeg）。

用法：python assets_ae.py [输出目录]   （默认 ae-agent/assets）

产出：
  seq/seq_0001..0006.png   弹跳小球序列帧（P-03 序列导入）
  tone.wav                 1.5s 440Hz 正弦音（音频轨道）
  clip.mp4                 320x180 30fps 1.5s 运动色条（P-02/C-02 素材）
  greenscreen.mp4          绿幕人物（Keylight R-01~R-04 素材）
  track_frames/ + track.mp4 + track_truth.json    运动红球（R-05/R-06 点跟踪）
  shake_frames/ + shake.mp4 + shake_truth.json    抖动画面（R-07 稳定）
  face_frames/ + face.png + face_truth.json       移动人脸（R-09 人脸跟踪）
  planar_frames/ + planar.mp4 + planar_truth.json 平面运动纹理（R-10 平面跟踪）
  shape_alpha.png          RGBA 图形（M-08 alpha 自动追踪）
  blob.png                 亮度图形（M-08 luma 自动追踪）
  bg_gradient.png          渐变背景（合成底图）
"""
import os
import sys
import json
import math
import wave
import struct

import numpy as np
import cv2

import aecheck

W, H = 320, 180


def _save_rgb(path, img):
    aecheck.save_image(img, path)


def _noise_bg(h, w, seed=7):
    rng = np.random.RandomState(seed)
    small = rng.randint(0, 255, (h // 8, w // 8, 3)).astype(np.uint8)
    bg = cv2.resize(small, (w, h), interpolation=cv2.INTER_CUBIC)
    bg = (bg.astype(np.float32) * 0.45 + 60).astype(np.uint8)
    for _ in range(40):
        x, y = int(rng.randint(0, w)), int(rng.randint(0, h))
        col = tuple(int(v) for v in rng.randint(30, 240, 3))
        cv2.rectangle(bg, (x, y), (x + int(rng.randint(8, 36)), y + int(rng.randint(8, 36))), col, -1)
    for _ in range(14):
        x, y = int(rng.randint(0, w)), int(rng.randint(0, h))
        col = tuple(int(v) for v in rng.randint(80, 255, 3))
        cv2.circle(bg, (x, y), int(rng.randint(4, 14)), col, -1)
    return bg


# --------------------------------------------------------------------------- 基础素材
def make_seq(out_dir, n=6, w=W, h=H):
    d = os.path.join(out_dir, "seq")
    os.makedirs(d, exist_ok=True)
    files = []
    for i in range(n):
        img = np.zeros((h, w, 3), dtype=np.uint8)
        img[:, :] = (20, 30, 50)
        t = i / float(n)
        x = int(40 + t * (w - 80))
        y = int(h - 40 - abs(math.sin(t * math.pi * 2)) * (h - 90))
        cv2.circle(img, (x, y), 18, (255, 180, 40), -1, cv2.LINE_AA)
        cv2.circle(img, (x - 5, y - 5), 5, (255, 240, 200), -1, cv2.LINE_AA)
        fn = os.path.join(d, "seq_%04d.png" % (i + 1))
        _save_rgb(fn, img)
        files.append(fn)
    return files


def make_tone(out_dir, secs=1.5, sr=44100, freq=440.0):
    n = int(secs * sr)
    fn = os.path.join(out_dir, "tone.wav")
    with wave.open(fn, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        frames = bytearray()
        for i in range(n):
            t = i / float(sr)
            env = min(1.0, t / 0.05) * min(1.0, (secs - t) / 0.05)
            v = int(12000 * env * math.sin(2 * math.pi * freq * t))
            frames += struct.pack("<h", v)
        w.writeframes(bytes(frames))
    return fn


def make_clip(out_dir, fps=30, n=45):
    tmp = os.path.join(out_dir, "_tmp_clip")
    os.makedirs(tmp, exist_ok=True)
    for i in range(n):
        img = np.zeros((H, W, 3), dtype=np.uint8)
        cols = [(230, 60, 60), (60, 200, 90), (70, 110, 230), (240, 200, 50), (200, 90, 220), (60, 210, 210)]
        bw = W // len(cols)
        for k, c in enumerate(cols):
            x0 = (k * bw + i * 3) % W
            cv2.rectangle(img, (x0, 0), (min(W, x0 + bw - 4), H), c, -1)
            if x0 + bw > W:
                cv2.rectangle(img, (0, 0), (x0 + bw - 4 - W, H), c, -1)
        cv2.putText(img, "CLIP %02d" % i, (20, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1, cv2.LINE_AA)
        _save_rgb(os.path.join(tmp, "c_%04d.png" % (i + 1)), img)
    out = os.path.join(out_dir, "clip.mp4")
    aecheck.frames_to_video(tmp, "c_%04d.png", out, fps=fps)
    for f in os.listdir(tmp):
        os.remove(os.path.join(tmp, f))
    os.rmdir(tmp)
    return out


def make_greenscreen(out_dir, fps=30, n=45):
    """绿幕人物：绿背景 + 肤色头部 + 蓝色衣服，人物从左向右移动并轻微起伏。"""
    tmp = os.path.join(out_dir, "_tmp_gs")
    os.makedirs(tmp, exist_ok=True)
    green = (20, 177, 64)  # RGB ≈ #14B140
    for i in range(n):
        img = np.zeros((H, W, 3), dtype=np.uint8)
        img[:, :] = green
        t = i / float(max(1, n - 1))
        cx = int(70 + t * 180)
        cy = int(96 + 4 * math.sin(t * math.pi * 4))
        # 衣服（身体）
        cv2.ellipse(img, (cx, cy + 62), (38, 52), 0, 0, 360, (40, 80, 190), -1, cv2.LINE_AA)
        # 脖子
        cv2.rectangle(img, (cx - 10, cy + 18), (cx + 10, cy + 40), (225, 180, 150), -1)
        # 头
        cv2.circle(img, (cx, cy - 6), 28, (235, 190, 160), -1, cv2.LINE_AA)
        # 头发
        cv2.ellipse(img, (cx, cy - 26), (28, 16), 0, 180, 360, (45, 35, 30), -1, cv2.LINE_AA)
        # 眼睛
        cv2.circle(img, (cx - 9, cy - 8), 3, (30, 30, 30), -1, cv2.LINE_AA)
        cv2.circle(img, (cx + 9, cy - 8), 3, (30, 30, 30), -1, cv2.LINE_AA)
        _save_rgb(os.path.join(tmp, "g_%04d.png" % (i + 1)), img)
    out = os.path.join(out_dir, "greenscreen.mp4")
    aecheck.frames_to_video(tmp, "g_%04d.png", out, fps=fps)
    for f in os.listdir(tmp):
        os.remove(os.path.join(tmp, f))
    os.rmdir(tmp)
    return out


# --------------------------------------------------------------------------- 跟踪类素材
def _save_frames_and_video(out_dir, name, frames, fps):
    d = os.path.join(out_dir, name + "_frames")
    os.makedirs(d, exist_ok=True)
    for i, img in enumerate(frames):
        _save_rgb(os.path.join(d, "%s_%04d.png" % (name, i + 1)), img)
    mp4 = os.path.join(out_dir, name + ".mp4")
    aecheck.frames_to_video(d, name + "_%04d.png", mp4, fps=fps)
    return d, mp4


def make_track(out_dir, fps=30, n=30):
    """运动红球：x 匀速右移 8px/帧，y 正弦起伏 25px。"""
    bg = _noise_bg(H, W, seed=11)
    bg = cv2.GaussianBlur(bg, (9, 9), 0)
    frames, truth = [], []
    for i in range(n):
        img = bg.copy()
        x = 50 + 8.0 * i
        y = 90 + 25.0 * math.sin(i * 0.35)
        cv2.circle(img, (int(round(x)), int(round(y))), 15, (230, 40, 40), -1, cv2.LINE_AA)
        cv2.circle(img, (int(round(x)) - 5, int(round(y)) - 5), 4, (255, 220, 220), -1, cv2.LINE_AA)
        frames.append(img)
        truth.append({"time": round(i / float(fps), 4), "x": round(x, 2), "y": round(y, 2)})
    d, mp4 = _save_frames_and_video(out_dir, "track", frames, fps)
    with open(os.path.join(out_dir, "track_truth.json"), "w", encoding="utf-8") as f:
        json.dump({"fps": fps, "start": {"x": 50, "y": 90}, "frames": truth}, f)
    return d, mp4


def make_shake(out_dir, fps=30, n=24):
    """抖动画面：400x260 纹理底图做旋转/缩放/平移后取 320x180 窗口。

    真值记录「画面内容的表观运动」：dx,dy（像素）、rotation（度）、scale（倍）。
    """
    BW, BH = 400, 260
    base = _noise_bg(BH, BW, seed=23)
    cv2.putText(base, "STABILIZE", (90, 140), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (250, 250, 250), 3, cv2.LINE_AA)
    bcx, bcy = BW / 2.0, BH / 2.0
    frames, truth = [], []
    # 第 0 帧的位移/缩放（运动量均相对第 0 帧）
    dx0 = 10.0 * math.sin(0)
    dy0 = 6.0 * math.cos(0)
    rot0 = 2.5 * math.sin(0)
    sc0 = 1.0 + 0.03 * math.sin(0)
    for i in range(n):
        t = i / float(fps)
        dx = 10.0 * math.sin(i * 0.5)       # 内容向右偏移
        dy = 6.0 * math.cos(i * 0.4)
        rot = 2.5 * math.sin(i * 0.3)       # 内容旋转（度）
        sc = 1.0 + 0.03 * math.sin(i * 0.25)
        a = sc * math.cos(math.radians(rot))
        b = -sc * math.sin(math.radians(rot))
        c = sc * math.sin(math.radians(rot))
        d = sc * math.cos(math.radians(rot))
        # 底图中心 → 帧中心 + (dx, dy)
        tx = (W / 2.0 + dx) - (a * bcx + b * bcy)
        ty = (H / 2.0 + dy) - (c * bcx + d * bcy)
        M = np.float32([[a, b, tx], [c, d, ty]])
        img = cv2.warpAffine(base, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        frames.append(img)
        truth.append({"time": round(t, 4), "dx": round(dx - dx0, 3), "dy": round(dy - dy0, 3),
                      "rotation": round(rot - rot0, 3), "scale": round(sc / sc0, 4)})
    dname = "shake"
    d, mp4 = _save_frames_and_video(out_dir, dname, frames, fps)
    with open(os.path.join(out_dir, "shake_truth.json"), "w", encoding="utf-8") as f:
        json.dump({"fps": fps, "frames": truth}, f)
    return d, mp4


def make_face(out_dir, fps=30, n=20):
    """移动人脸：把 skimage 宇航员头像缩到 150x150 贴在 320x180 画布上，每帧右移 4px、下移 1px。"""
    from skimage import data
    astro = data.astronaut()  # 512x512 RGB
    face = cv2.cvtColor(astro, cv2.COLOR_RGB2BGR)
    face = cv2.resize(face, (170, 170), interpolation=cv2.INTER_AREA)
    face = cv2.cvtColor(face, cv2.COLOR_BGR2RGB)
    ref = np.full((H, W, 3), (40, 44, 52), dtype=np.uint8)
    ref[5:175, 20:190] = face
    _save_rgb(os.path.join(out_dir, "face.png"), ref)
    frames, truth = [], []
    for i in range(n):
        px = 20 + 4 * i
        py = 5 + 1 * i
        img = np.full((H, W, 3), (40, 44, 52), dtype=np.uint8)
        y2 = min(H, py + 170)
        img[py:y2, px:px + 170] = face[:y2 - py]
        frames.append(img)
        truth.append({"time": round(i / float(fps), 4), "dx": 4 * i, "dy": 1 * i})
    d, mp4 = _save_frames_and_video(out_dir, "face", frames, fps)
    # 用 Haar 在首帧测出人脸基准框，作为真值基准
    try:
        import aetrack
        det = aetrack.detect_faces([frames[0]], fps=fps, fill_gaps=False)
        base = {k: det[0][k] for k in ("x", "y", "width", "height", "cx", "cy")} if det else None
    except Exception:
        base = None
    with open(os.path.join(out_dir, "face_truth.json"), "w", encoding="utf-8") as f:
        json.dump({"fps": fps, "base": base, "frames": truth}, f)
    return d, mp4


def make_planar(out_dir, fps=30, n=20):
    """平面运动纹理：底图 420x300 的彩色几何图案，逐帧平移/旋转/缩放后取 320x180 窗口。

    真值记录 ROI 中心（默认取画面中心 200x120 区域）的轨迹 x,y,rotation,scale。
    """
    BW, BH = 420, 300
    base = np.full((BH, BW, 3), 28, dtype=np.uint8)
    rng = np.random.RandomState(5)
    for gy in range(6):
        for gx in range(8):
            col = tuple(int(v) for v in rng.randint(50, 240, 3))
            x0, y0 = 15 + gx * 50, 15 + gy * 45
            if (gx + gy) % 2 == 0:
                cv2.rectangle(base, (x0, y0), (x0 + 34, y0 + 30), col, -1)
            else:
                cv2.circle(base, (x0 + 17, y0 + 15), 14, col, -1, cv2.LINE_AA)
    cv2.rectangle(base, (0, 0), (BW - 1, BH - 1), (240, 240, 240), 2)
    bcx, bcy = BW / 2.0, BH / 2.0
    # 帧 0：不旋转不缩放，ROI 中心 = (160, 90) → 底图坐标 (bcx, bcy)
    frames, truth = [], []
    for i in range(n):
        t = i / float(fps)
        tx = 2.0 * i
        ty = 1.5 * i
        rot = 5.0 * math.sin(i * 0.3)
        sc = 1.0 + 0.04 * math.sin(i * 0.2)
        a = sc * math.cos(math.radians(rot))
        b = -sc * math.sin(math.radians(rot))
        c = sc * math.sin(math.radians(rot))
        d = sc * math.cos(math.radians(rot))
        tx0 = (W / 2.0 + tx) - (a * bcx + b * bcy)
        ty0 = (H / 2.0 + ty) - (c * bcx + d * bcy)
        M = np.float32([[a, b, tx0], [c, d, ty0]])
        img = cv2.warpAffine(base, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        frames.append(img)
        truth.append({"time": round(t, 4), "x": round(W / 2.0 + tx, 2), "y": round(H / 2.0 + ty, 2),
                      "rotation": round(rot, 3), "scale": round(sc, 4)})
    d, mp4 = _save_frames_and_video(out_dir, "planar", frames, fps)
    with open(os.path.join(out_dir, "planar_truth.json"), "w", encoding="utf-8") as f:
        json.dump({"fps": fps, "roi": [60, 30, 200, 120], "frames": truth}, f)
    return d, mp4


# --------------------------------------------------------------------------- 蒙版类素材
def make_shape_alpha(out_dir, w=W, h=H):
    """RGBA：透明底上的白色五角星、圆、圆环（中间透明孔）。"""
    img = np.zeros((h, w, 4), dtype=np.uint8)
    cv2.circle(img, (80, 90), 34, (255, 255, 255, 255), -1, cv2.LINE_AA)
    pts = []
    cx, cy, r = 180, 85, 38
    for k in range(10):
        rr = r if k % 2 == 0 else r * 0.45
        ang = -math.pi / 2 + k * math.pi / 5
        pts.append([int(round(cx + rr * math.cos(ang))), int(round(cy + rr * math.sin(ang)))])
    cv2.fillPoly(img, [np.int32(pts)], (255, 255, 255, 255), cv2.LINE_AA)
    cv2.circle(img, (260, 125), 36, (255, 255, 255, 255), -1, cv2.LINE_AA)
    cv2.circle(img, (260, 125), 16, (0, 0, 0, 0), -1, cv2.LINE_AA)
    fn = os.path.join(out_dir, "shape_alpha.png")
    _save_rgb(fn, img)
    return fn


def make_blob(out_dir, w=W, h=H):
    """亮度图：白底深色椭圆 + 深色矩形。"""
    img = np.full((h, w, 3), 245, dtype=np.uint8)
    cv2.ellipse(img, (150, 85), (70, 40), 0, 0, 360, (25, 25, 25), -1, cv2.LINE_AA)
    cv2.rectangle(img, (40, 135), (110, 168), (35, 35, 35), -1)
    fn = os.path.join(out_dir, "blob.png")
    _save_rgb(fn, img)
    return fn


def make_bg_gradient(out_dir, w=W, h=H):
    img = np.zeros((h, w, 3), dtype=np.uint8)
    for y in range(h):
        k = y / float(h - 1)
        img[y, :] = (int(18 + 40 * k), int(24 + 30 * k), int(48 + 90 * k))
    fn = os.path.join(out_dir, "bg_gradient.png")
    _save_rgb(fn, img)
    return fn


def make_all(out_dir=None):
    out_dir = os.path.abspath(out_dir or os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets"))
    os.makedirs(out_dir, exist_ok=True)
    res = {}
    res["seq"] = make_seq(out_dir)
    res["tone"] = make_tone(out_dir)
    res["clip"] = make_clip(out_dir)
    res["greenscreen"] = make_greenscreen(out_dir)
    res["track"] = make_track(out_dir)
    res["shake"] = make_shake(out_dir)
    res["face"] = make_face(out_dir)
    res["planar"] = make_planar(out_dir)
    res["shape_alpha"] = make_shape_alpha(out_dir)
    res["blob"] = make_blob(out_dir)
    res["bg"] = make_bg_gradient(out_dir)

    def _rel(v):
        """manifest 记录相对 assets 目录的路径（可移植，不含本机绝对路径）"""
        if isinstance(v, str):
            try:
                rel = os.path.relpath(v, out_dir)
                if not rel.startswith(".."):
                    return rel.replace("\\", "/")
            except ValueError:
                pass
            return v
        if isinstance(v, list):
            return [_rel(x) for x in v]
        return v

    rel_res = {k: _rel(v) for k, v in res.items()}
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(rel_res, f, ensure_ascii=False, indent=2)
    return res


if __name__ == "__main__":
    d = sys.argv[1] if len(sys.argv) > 1 else None
    r = make_all(d)
    print(json.dumps(r, ensure_ascii=False, indent=2))
