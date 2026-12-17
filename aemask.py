# -*- coding: utf-8 -*-
"""aemask —— 蒙版轮廓数据计算（供 AE 的 M-07 / M-08 写入蒙版）。

背景：AE 22.0 脚本 API 不能把文字直接转成蒙版轮廓，也没有「自动追踪」的脚本接口。
本模块用 fontTools 读取字形轮廓、用 OpenCV 提取位图轮廓，输出 AE 运行时可用的 contours：

    contours = [{"points": [[x, y], ...], "closed": True, "mode": "add"|"subtract"}, ...]

  text_outlines(text, font, size, x, y, ...)   M-07 文字转轮廓蒙版（字形轮廓，二次/三次贝塞尔采样为折线）
  auto_trace(image, ...)                       M-08 自动追踪（alpha 或亮度阈值 → findContours → 多边形逼近）

坐标说明：输出为合成像素坐标（y 向下）。文字基线位于 y，x 为对齐锚点（left/center/right）。
"""
import os
import math

import numpy as np

FONT_DIRS = [
    os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"),
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Fonts"),
]

FONT_ALIASES = {
    "yahei": "msyh.ttc", "msyh": "msyh.ttc", "microsoftyahei": "msyh.ttc",
    "yahei-bold": "msyhbd.ttc", "microsoftyahei-bold": "msyhbd.ttc",
    "simhei": "simhei.ttf", "simsun": "simsun.ttc", "kaiti": "simkai.ttf",
    "fangsong": "simfang.ttf", "dengxian": "Deng.ttf", "dengxian-bold": "Dengb.ttf",
    "arial": "arial.ttf", "arial-bold": "arialbd.ttf", "consola": "consola.ttf",
    "times": "times.ttf", "segoe": "segoeui.ttf", "impact": "impact.ttf",
}


def resolve_font(font):
    """把字体名/别名/路径解析成字体文件路径。"""
    if os.path.isfile(font):
        return font
    key = str(font).lower().replace(" ", "")
    cand = FONT_ALIASES.get(key, font if "." in str(font) else None)
    names = [cand] if cand else []
    names += [font, font + ".ttf", font + ".ttc"]
    for d in FONT_DIRS:
        if not os.path.isdir(d):
            continue
        for n in names:
            if not n:
                continue
            p = os.path.join(d, n)
            if os.path.isfile(p):
                return p
        # 忽略大小写再找一次
        low = {f.lower(): f for f in os.listdir(d)}
        for n in names:
            if n and n.lower() in low:
                return os.path.join(d, low[n.lower()])
    raise FileNotFoundError("找不到字体: %s（可传字体文件绝对路径）" % font)


# --------------------------------------------------------------------------- 曲线离散化
def _quad(p0, p1, p2, n=8):
    out = []
    for i in range(1, n + 1):
        t = i / float(n)
        mt = 1.0 - t
        out.append((mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0],
                    mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1]))
    return out


def _cubic(p0, p1, p2, p3, n=12):
    out = []
    for i in range(1, n + 1):
        t = i / float(n)
        mt = 1.0 - t
        a, b, c, d = mt ** 3, 3 * mt * mt * t, 3 * mt * t * t, t ** 3
        out.append((a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0],
                    a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1]))
    return out


def _flatten_pen_value(value, glyph_set):
    """把 RecordingPen.value 解析成若干闭合折线（字体坐标，y 向上）。"""
    from fontTools.pens.recordingPen import DecomposingRecordingPen
    # 用 DecomposingRecordingPen 重新走一遍以展开复合字形
    pen = DecomposingRecordingPen(glyph_set)
    for op, args in value:
        getattr(pen, op)(*args)
    contours = []
    cur = []
    pos = None
    for op, args in pen.value:
        if op == "moveTo":
            if len(cur) >= 2:
                contours.append(cur)
            cur = [tuple(args[0])]
            pos = tuple(args[0])
        elif op == "lineTo":
            cur.append(tuple(args[0]))
            pos = tuple(args[0])
        elif op == "curveTo":
            pts = [tuple(a) for a in args]
            if len(pts) == 3:
                cur.extend(_cubic(pos, pts[0], pts[1], pts[2]))
                pos = pts[2]
            elif len(pts) == 2:
                cur.extend(_cubic(pos, pts[0], pts[0], pts[1]))
                pos = pts[1]
        elif op == "qCurveTo":
            pts = [tuple(a) if a is not None else None for a in args]
            # TrueType 多段二次曲线：末尾为在曲线点，前面为控制点
            offs = pts[:-1]
            end = pts[-1]
            if end is None:
                # 全离线点（罕见）：以首尾中点收尾
                if len(pts) > 1:
                    first = pts[0]
                    last = pts[-2]
                    start = ((first[0] + last[0]) / 2.0, (first[1] + last[1]) / 2.0)
                    pos = start
                    offs = pts[:-1]
                    end = start
                else:
                    continue
            for k, ctrl in enumerate(offs):
                if ctrl is None:
                    continue
                if k < len(offs) - 1:
                    nxt = offs[k + 1]
                    if nxt is None:
                        nxt = end
                    on = ((ctrl[0] + nxt[0]) / 2.0, (ctrl[1] + nxt[1]) / 2.0)
                else:
                    on = end
                cur.extend(_quad(pos, ctrl, on))
                pos = on
            pos = end
        elif op in ("closePath", "endPath"):
            if len(cur) >= 2:
                contours.append(cur)
            cur = []
    if len(cur) >= 2:
        contours.append(cur)
    # 去掉相邻重复点与末尾闭合重复点
    cleaned = []
    for c in contours:
        out = []
        for p in c:
            if not out or abs(p[0] - out[-1][0]) > 1e-6 or abs(p[1] - out[-1][1]) > 1e-6:
                out.append(p)
        if len(out) > 1 and abs(out[0][0] - out[-1][0]) < 1e-6 and abs(out[0][1] - out[-1][1]) < 1e-6:
            out.pop()
        if len(out) >= 3:
            cleaned.append(out)
    return cleaned


def _signed_area(pts):
    s = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        s += x1 * y2 - x2 * y1
    return s / 2.0


def _assign_modes(contours):
    """按包含关系（嵌套深度）分配 add/subtract：奇数层为孔洞。"""
    import cv2
    polys = [np.float32(c).reshape(-1, 1, 2) for c in contours]
    out = []
    for i, c in enumerate(contours):
        depth = 0
        p = (float(c[0][0]), float(c[0][1]))
        for j, poly in enumerate(polys):
            if i == j:
                continue
            if cv2.pointPolygonTest(poly, p, False) >= 0:
                # 面积更大的才算容器
                if abs(_signed_area(c)) <= abs(_signed_area(contours[j])) + 1e-6:
                    depth += 1
        out.append("subtract" if depth % 2 == 1 else "add")
    return out


def simplify_points(points, epsilon=0.8):
    """多边形逼近（Douglas-Peucker）。"""
    import cv2
    if epsilon <= 0 or len(points) <= 4:
        return points
    arr = np.float32(points).reshape(-1, 1, 2)
    ap = cv2.approxPolyDP(arr, float(epsilon), True)
    return [[float(p[0][0]), float(p[0][1])] for p in ap]


# --------------------------------------------------------------------------- M-07 文字轮廓
def text_outlines(text, font="yahei", size=120, x=100, y=300, align="left",
                  tracking=0, line_spacing=None, epsilon=0.6, lines=None,
                  max_contours=200):
    """把文字转成轮廓蒙版数据（M-07）。

    参数：text 文本（可含 \\n）；font 字体名/别名/路径；size 字号（px）；
          x,y 首行基线锚点（align: left/center/right）；tracking 字距（AE 的 1/1000 em）；
          epsilon 折线简化容差（px，0 表示不简化）；lines 可显式指定每行文本列表。
    返回 {contours:[{points,closed,mode}], num_contours, bbox, width, lines, font_path}
    """
    from fontTools.ttLib import TTFont
    from fontTools.pens.recordingPen import RecordingPen

    fpath = resolve_font(font)
    kwargs = {}
    if fpath.lower().endswith((".ttc", ".otc")):
        kwargs["fontNumber"] = 0
    tt = TTFont(fpath, lazy=True, **kwargs)
    glyph_set = tt.getGlyphSet()
    cmap = tt.getBestCmap() or {}
    hmtx = tt["hmtx"]
    upm = float(tt["head"].unitsPerEm)
    scale = float(size) / upm
    if lines is None:
        lines = str(text).split("\n")
    lsp = float(line_spacing) if line_spacing else float(size) * 1.2
    track_em = float(tracking) / 1000.0

    all_contours = []  # (points, line_index)
    line_infos = []
    for li, line in enumerate(lines):
        # 计算行宽
        glyphs = []
        width_units = 0.0
        for ch in line:
            gname = cmap.get(ord(ch))
            if gname is None:
                gname = ".notdef"
            adv = float(hmtx[gname][0]) if gname in hmtx.metrics else 0.0
            glyphs.append((gname, width_units, adv))
            width_units += adv + track_em * upm
        line_w = width_units * scale
        if align == "center":
            ox = float(x) - line_w / 2.0
        elif align == "right":
            ox = float(x) - line_w
        else:
            ox = float(x)
        by = float(y) + li * lsp
        line_infos.append({"text": line, "x": round(ox, 2), "baseline": round(by, 2), "width": round(line_w, 2)})
        for gname, pen_x, _adv in glyphs:
            pen = RecordingPen()
            try:
                glyph_set[gname].draw(pen)
            except Exception:
                continue
            polys = _flatten_pen_value(pen.value, glyph_set)
            for poly in polys:
                pts = [[ox + (pen_x + px) * scale, by - py * scale] for (px, py) in poly]
                if epsilon and epsilon > 0:
                    pts = simplify_points(pts, epsilon)
                if len(pts) >= 3:
                    all_contours.append(pts)
            if len(all_contours) >= max_contours:
                break
        if len(all_contours) >= max_contours:
            break
    if not all_contours:
        raise ValueError("文字轮廓为空: %r" % (text,))
    modes = _assign_modes(all_contours)
    contours = []
    for pts, m in zip(all_contours, modes):
        contours.append({"points": [[round(float(p[0]), 2), round(float(p[1]), 2)] for p in pts],
                         "closed": True, "mode": m})
    xs = [p[0] for c in contours for p in c["points"]]
    ys = [p[1] for c in contours for p in c["points"]]
    return {
        "contours": contours,
        "num_contours": len(contours),
        "num_points": sum(len(c["points"]) for c in contours),
        "bbox": [round(min(xs), 2), round(min(ys), 2), round(max(xs) - min(xs), 2), round(max(ys) - min(ys), 2)],
        "lines": line_infos,
        "font_path": fpath,
        "size": float(size),
    }


# --------------------------------------------------------------------------- M-08 自动追踪
def auto_trace(image, x=0, y=0, scale=1.0, mode="alpha", threshold=None, invert=False,
               min_area=40, epsilon=1.5, blur=0, max_contours=60, channel=None):
    """位图自动追踪为轮廓（M-08）。

    image: 图片路径或 numpy 数组（RGB/RGBA/灰度）。
    mode:  "alpha" 按透明通道（>threshold 为前景）；"luma" 按亮度（<threshold 为前景，invert 反向）。
    threshold: alpha 默认 128；luma 默认 None（用 Otsu 自动阈值）。
    x,y,scale: 输出坐标偏移与缩放（把素材像素坐标映射到合成坐标）。
    返回 {contours, num_contours, num_points, bbox, area_ratio}
    """
    import cv2
    from aecheck import load_image
    img = load_image(image, alpha=True) if isinstance(image, str) else image
    if img.ndim == 2:
        img = np.stack([img, img, img], axis=2)
    if img.shape[2] == 3:
        if mode == "alpha":
            raise ValueError("图片无透明通道，无法按 alpha 追踪；请改用 mode='luma'")
        img = np.concatenate([img, np.full(img.shape[:2] + (1,), 255, dtype=np.uint8)], axis=2)
    if mode == "alpha":
        th = 128 if threshold is None else int(threshold)
        mask = (img[:, :, 3] > th).astype(np.uint8) * 255
    else:
        if channel is not None:
            ch = img[:, :, int(channel)].astype(np.uint8)
        else:
            ch = cv2.cvtColor(img[:, :, :3], cv2.COLOR_RGB2GRAY)
        if blur and int(blur) > 0:
            k = int(blur) * 2 + 1
            ch = cv2.GaussianBlur(ch, (k, k), 0)
        if threshold is None:
            _t, mask = cv2.threshold(ch, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        else:
            t = int(threshold)
            mask = (ch > t).astype(np.uint8) * 255 if invert else (ch < t).astype(np.uint8) * 255
        if invert and threshold is None:
            mask = 255 - mask
    if blur and int(blur) > 0 and mode == "alpha":
        k = int(blur) * 2 + 1
        mask = cv2.GaussianBlur(mask, (k, k), 0)
        mask = (mask > 127).astype(np.uint8) * 255

    # RETR_CCOMP: 两层结构（外轮廓 parent=-1，孔洞 parent>=0）
    contours, hierarchy = cv2.findContours(mask, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    out = []
    total_area = 0.0
    if hierarchy is not None and len(contours) > 0:
        hier = hierarchy[0]
        # 先按外轮廓面积排序过滤
        items = []
        for i, cnt in enumerate(contours):
            area = cv2.contourArea(cnt)
            parent = hier[i][3]
            if parent == -1:
                if area < float(min_area):
                    continue
                total_area += area
                items.append((area, i))
        items.sort(reverse=True)
        items = items[:int(max_contours)]
        keep = set(i for _a, i in items)
        # 把保留外轮廓的子轮廓（孔洞）也带上
        for i, cnt in enumerate(contours):
            parent = hier[i][3]
            is_outer = parent == -1
            if is_outer and i not in keep:
                continue
            if (not is_outer) and parent not in keep:
                continue
            area = cv2.contourArea(cnt)
            if (not is_outer) and area < max(4.0, float(min_area) * 0.2):
                continue
            pts = cnt.reshape(-1, 2).astype(np.float32)
            if epsilon and epsilon > 0:
                ap = cv2.approxPolyDP(pts.reshape(-1, 1, 2), float(epsilon), True)
                pts = ap.reshape(-1, 2)
            if len(pts) < 3:
                continue
            out.append({
                "points": [[round(float(x + p[0] * scale), 2), round(float(y + p[1] * scale), 2)] for p in pts],
                "closed": True,
                "mode": "add" if is_outer else "subtract",
                "_area": float(area),
                "_outer": bool(is_outer),
            })
    if not out:
        raise ValueError("未追踪到任何轮廓（检查阈值/最小面积）")
    # 外轮廓在前，孔洞紧跟其后
    out.sort(key=lambda c: (0 if c["_outer"] else 1, -c["_area"]))
    areas = [c.pop("_area") for c in out]
    for c in out:
        c.pop("_outer", None)
    xs = [p[0] for c in out for p in c["points"]]
    ys = [p[1] for c in out for p in c["points"]]
    return {
        "contours": out,
        "num_contours": len(out),
        "num_points": sum(len(c["points"]) for c in out),
        "bbox": [round(min(xs), 2), round(min(ys), 2), round(max(xs) - min(xs), 2), round(max(ys) - min(ys), 2)],
        "area_ratio": round(float(total_area) / float(mask.shape[0] * mask.shape[1]), 5),
        "areas": [round(a, 1) for a in areas[:20]],
    }
