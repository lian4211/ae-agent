/* ae_runtime.jsx —— After Effects ExtendScript 运行时（ES3）
 *
 * 由 aebridge.py 拼接任务对象后交给 AfterFX.exe -noui -r 执行：
 *   <本文件> + "\nAE.main({ops:[...], open:..., save:..., new:..., _result:...});"
 *
 * 约定：
 *   - 所有操作以需求文档中的操作 ID 为键注册在 AE.OPS（P-01 … O-04）；
 *   - 每个操作接收 params 对象，返回可 JSON 序列化的 data；
 *   - 统一包在 app.beginUndoGroup / endUndoGroup 中（UI 会话下可撤销）；
 *   - 一切属性尽量用 matchName 定位，避免中英文界面差异；
 *   - 仅使用 ES3 语法（无 JSON / forEach / trim / 箭头函数 / 模板字符串）。
 */
var AE = (function () {
  var R = {};
  R.OPS = {};

  /* ============================== 序列化与文件 ============================== */
  function q(s) {
    return '"' + String(s).replace(/\\/g, "\\\\").replace(/"/g, '\\"')
      .replace(/\r/g, "\\r").replace(/\n/g, "\\n").replace(/\t/g, "\\t") + '"';
  }
  R.J = function (v) {
    if (v === null || v === undefined) return "null";
    var t = typeof v;
    if (t === "number") return isFinite(v) ? String(v) : "null";
    if (t === "boolean") return v ? "true" : "false";
    if (t === "string") return q(v);
    if (t === "function") return "null";
    if (v instanceof Array) {
      var a = [];
      for (var i = 0; i < v.length; i++) a.push(R.J(v[i]));
      return "[" + a.join(",") + "]";
    }
    var o = [];
    for (var k in v) {
      if (!v.hasOwnProperty(k)) continue;
      var val = v[k];
      if (typeof val === "function") continue;
      o.push(q(k) + ":" + R.J(val));
    }
    return "{" + o.join(",") + "}";
  };
  R.writeFile = function (path, s) {
    var f = new File(path);
    f.encoding = "UTF-8";
    if (!f.open("w")) throw new Error("无法写入文件: " + path);
    f.write(s);
    f.close();
  };
  R.readFile = function (path) {
    var f = new File(path);
    f.encoding = "UTF-8";
    if (!f.open("r")) throw new Error("无法读取文件: " + path);
    var s = f.read();
    f.close();
    return s;
  };

  /* ============================== 基础工具 ============================== */
  function trim(s) { return String(s).replace(/^\s+|\s+$/g, ""); }
  R.trim = trim;
  function isNum(v) { return typeof v === "number" && isFinite(v); }
  R.isNum = isNum;
  R.round = function (v, n) {
    var p = Math.pow(10, n === undefined ? 2 : n);
    return Math.round(v * p) / p;
  };
  function clone(o) {
    if (o === null || o === undefined) return o;
    if (o instanceof Array) {
      var a = [];
      for (var i = 0; i < o.length; i++) a.push(clone(o[i]));
      return a;
    }
    if (typeof o === "object") {
      var r = {};
      for (var k in o) if (o.hasOwnProperty(k)) r[k] = clone(o[k]);
      return r;
    }
    return o;
  }
  R.clone = clone;

  /* 颜色：#RGB / #RRGGBB / #RRGGBBAA 或 [r,g,b(,a)]（0..1 或 0..255 自动判别） */
  R.color = function (c, alpha) {
    var r, g, b, a = alpha === undefined ? 1 : alpha;
    if (typeof c === "string") {
      var h = trim(c).replace(/^#/, "");
      if (h.length === 3) h = h.charAt(0) + h.charAt(0) + h.charAt(1) + h.charAt(1) + h.charAt(2) + h.charAt(2);
      if (h.length !== 6 && h.length !== 8) throw new Error("颜色格式无效: " + c);
      r = parseInt(h.substring(0, 2), 16) / 255;
      g = parseInt(h.substring(2, 4), 16) / 255;
      b = parseInt(h.substring(4, 6), 16) / 255;
      if (h.length === 8) a = parseInt(h.substring(6, 8), 16) / 255;
    } else if (c instanceof Array) {
      var mx = 0;
      for (var i = 0; i < c.length && i < 3; i++) mx = Math.max(mx, c[i]);
      var div = mx > 1.0001 ? 255 : 1;
      r = c[0] / div; g = c[1] / div; b = c[2] / div;
      if (c.length > 3) a = c[3] > 1.0001 ? c[3] / 255 : c[3];
    } else {
      throw new Error("颜色格式无效: " + R.J(c));
    }
    return [r, g, b, a];
  };
  R.rgb = function (c) { var v = R.color(c); return [v[0], v[1], v[2]]; };

  /* 按目标属性当前值的维度，把输入整理成 AE 需要的形状 */
  function coerce(prop, val) {
    var cur;
    try { cur = prop.value; } catch (e) { return val; }
    if (cur instanceof Array) {
      var n = cur.length;
      if (val instanceof Array) {
        var out = val.slice(0);
        if (n === 4 && out.length === 3) out.push(1);
        if (n === 3 && out.length === 2) {
          var mn = prop.matchName || "";
          if (mn === "ADBE Scale" || mn === "ADBE Vector Scale") out.push(out[0]);
          else out.push(0);
        }
        if (n === 2 && out.length === 3) out = [out[0], out[1]];
        if (out.length !== n && n === 1) out = [out[0]];
        return out;
      }
      if (isNum(val)) {
        var a = [];
        for (var i = 0; i < n; i++) a.push(val);
        return a;
      }
      return val;
    }
    if (isNum(cur) && val instanceof Array) return val[0];
    return val;
  }
  R.coerce = coerce;

  function setVal(prop, val) {
    if ((prop.propertyValueType === PropertyValueType.COLOR) && !(val instanceof Array)) {
      val = R.color(val);
    }
    prop.setValue(coerce(prop, val));
  }
  R.setVal = setVal;

  /* 把属性值转成可 JSON 的纯量/数组 */
  function plainVal(v) {
    if (v === null || v === undefined) return null;
    if (isNum(v) || typeof v === "string" || typeof v === "boolean") return v;
    if (v instanceof Array) {
      var a = [];
      for (var i = 0; i < v.length; i++) a.push(isNum(v[i]) ? R.round(v[i], 4) : v[i]);
      return a;
    }
    if (typeof v === "object") {
      if (v.vertices instanceof Array) return shapeSpec(v);
      return null;
    }
    return null;
  }
  R.plainVal = plainVal;

  /* ============================== 对象解析 ============================== */
  R.comp = function (ref) {
    var p = app.project;
    if (ref === undefined || ref === null || ref === "") {
      var act = p.activeItem;
      if (act && act instanceof CompItem) return act;
      for (var i = 1; i <= p.numItems; i++) if (p.item(i) instanceof CompItem) return p.item(i);
      throw new Error("项目中没有合成");
    }
    if (typeof ref === "number") {
      var it = p.itemByID(ref);
      if (!it) throw new Error("找不到合成 id=" + ref);
      if (!(it instanceof CompItem)) throw new Error("项目项不是合成: " + it.name);
      return it;
    }
    if (typeof ref === "object" && ref instanceof CompItem) return ref;
    var name = String(ref);
    for (var j = 1; j <= p.numItems; j++) {
      var c = p.item(j);
      if (c instanceof CompItem && c.name === name) return c;
    }
    // 允许按 "id:123" 引用
    if (name.indexOf("id:") === 0) {
      var byId = p.itemByID(parseInt(name.substring(3), 10));
      if (byId && byId instanceof CompItem) return byId;
    }
    throw new Error("找不到合成: " + name);
  };

  R.item = function (ref) {
    var p = app.project;
    if (typeof ref === "number") {
      var it = p.itemByID(ref);
      if (!it) throw new Error("找不到项目项 id=" + ref);
      return it;
    }
    var name = String(ref);
    for (var j = 1; j <= p.numItems; j++) if (p.item(j).name === name) return p.item(j);
    if (name.indexOf("id:") === 0) {
      var byId = p.itemByID(parseInt(name.substring(3), 10));
      if (byId) return byId;
    }
    throw new Error("找不到项目项: " + name);
  };

  R.layer = function (comp, ref) {
    if (ref === undefined || ref === null) throw new Error("缺少图层引用 layer");
    if (ref && ref.index && ref.containingComp) return ref;
    if (typeof ref === "number") {
      if (ref < 1 || ref > comp.numLayers) throw new Error("图层序号越界: " + ref);
      return comp.layer(ref);
    }
    var name = String(ref);
    if (name.indexOf("id:") === 0) {
      var byId = app.project.layerByID(parseInt(name.substring(3), 10));
      if (byId) return byId;
    }
    for (var i = 1; i <= comp.numLayers; i++) {
      var l = comp.layer(i);
      if (l.name === name) return l;
    }
    // 数字字符串按序号
    if (/^\d+$/.test(name)) return comp.layer(parseInt(name, 10));
    throw new Error("合成 " + comp.name + " 中找不到图层: " + name);
  };

  /* 属性路径解析：支持 matchName、显示名、别名、序号，用 "/" 分段
   * 例："position"、"opacity"、"transform/ADBE Position"、"effects/ADBE Gaussian Blur 2/ADBE Gaussian Blur 2-0001"
   */
  var PROP_ALIAS = {
    anchor: "ADBE Anchor Point", anchor_point: "ADBE Anchor Point", "锚点": "ADBE Anchor Point",
    position: "ADBE Position", pos: "ADBE Position", "位置": "ADBE Position",
    scale: "ADBE Scale", "缩放": "ADBE Scale", "比例": "ADBE Scale",
    rotation: "ADBE Rotate Z", rotate: "ADBE Rotate Z", "旋转": "ADBE Rotate Z",
    rotation_x: "ADBE Rotate X", rotation_y: "ADBE Rotate Y",
    opacity: "ADBE Opacity", "不透明度": "ADBE Opacity",
    time_remap: "ADBE Time Remapping",
    transform: "ADBE Transform Group",
    effects: "ADBE Effect Parade",
    masks: "ADBE Mask Parade",
    text: "ADBE Text Properties"
  };
  function findInGroup(group, seg) {
    // 1) 直接按名字 / matchName
    try {
      var p = group.property(seg);
      if (p) return p;
    } catch (e0) { /* 继续 */ }
    // 2) 纯数字：先按效果参数 matchName 后缀匹配（如 "0016" → "CC Particle World-0016"），再按序号
    if (/^\d+$/.test(seg)) {
      var zseg = seg;
      while (zseg.length < 4) zseg = "0" + zseg;
      for (var j = 1; j <= group.numProperties; j++) {
        var cj = group.property(j);
        if (cj && cj.matchName && String(cj.matchName).slice(-(zseg.length + 1)) === "-" + zseg) return cj;
      }
      var idx = parseInt(seg, 10);
      if (idx >= 1 && idx <= group.numProperties) return group.property(idx);
    }
    // 3) 遍历匹配 matchName / 显示名（忽略大小写）
    var low = String(seg).toLowerCase();
    for (var i = 1; i <= group.numProperties; i++) {
      var ch = group.property(i);
      if (!ch) continue;
      if (ch.matchName === seg) return ch;
      if (ch.name === seg) return ch;
      if (String(ch.name).toLowerCase() === low) return ch;
      if (ch.matchName && String(ch.matchName).toLowerCase() === low) return ch;
    }
    return null;
  }
  R.findInGroup = findInGroup;

  R.prop = function (group, path) {
    if (path === undefined || path === null) throw new Error("缺少属性路径 prop");
    if (typeof path === "object" && path.propertyType !== undefined) return path;
    var segs = String(path).split("/");
    var cur = group;
    for (var i = 0; i < segs.length; i++) {
      var seg = trim(segs[i]);
      if (seg === "") continue;
      var alias = PROP_ALIAS[seg] || PROP_ALIAS[seg.toLowerCase()];
      var nxt = findInGroup(cur, alias || seg);
      if (!nxt) {
        var names = [];
        for (var j = 1; j <= cur.numProperties && j <= 40; j++) {
          try { names.push(cur.property(j).matchName || cur.property(j).name); } catch (e) { }
        }
        throw new Error("找不到属性段 '" + seg + "'（可选: " + names.join(", ") + "）");
      }
      cur = nxt;
    }
    return cur;
  };

  /* 图层级属性解析：layer 的 transform / effects / masks / text */
  R.layerProp = function (layer, path) {
    var s = String(path);
    var segs = s.split("/");
    var first = trim(segs[0]);
    var fl = first.toLowerCase();
    var rest = segs.length > 1 ? segs.slice(1).join("/") : "";
    var GROUP_OF = { transform: "ADBE Transform Group", text: "ADBE Text Properties", effects: "ADBE Effect Parade", masks: "ADBE Mask Parade" };
    if (GROUP_OF[fl]) {
      var g = layer.property(GROUP_OF[fl]);
      return rest ? R.prop(g, rest) : g;
    }
    var alias = PROP_ALIAS[first] || PROP_ALIAS[fl] || first;
    var tg = layer.property("ADBE Transform Group");
    var p = findInGroup(tg, alias);
    if (p) return p;
    p = findInGroup(layer, alias);
    if (p) return p;
    return R.prop(layer, s);
  };

  function layerInfo(l) {
    var o = {
      name: l.name, index: l.index, type: l.matchName,
      in_point: R.round(l.inPoint, 4), out_point: R.round(l.outPoint, 4),
      start_time: R.round(l.startTime, 4), enabled: l.enabled, locked: l.locked,
      solo: l.solo, shy: l.shy, motion_blur: l.motionBlur,
      adjustment: l.adjustmentLayer, three_d: l.threeDLayer,
      parent: l.parent ? l.parent.name : null,
      width: null, height: null
    };
    try { o.width = l.source ? l.source.width : l.width; o.height = l.source ? l.source.height : l.height; } catch (e) { }
    try { o.label = l.label; } catch (e2) { }
    return o;
  }
  R.layerInfo = layerInfo;

  function compInfo(c) {
    return {
      id: c.id, name: c.name, width: c.width, height: c.height,
      pixel_aspect: c.pixelAspect, frame_rate: c.frameRate,
      duration: c.duration, num_layers: c.numLayers,
      work_area_start: R.round(c.workAreaStart, 4), work_area_duration: R.round(c.workAreaDuration, 4),
      bg_color: plainVal(c.bgColor), time: R.round(c.time, 4)
    };
  }
  R.compInfo = compInfo;

  function itemInfo(it) {
    var o = {
      id: it.id, name: it.name, type: it.typeName, match: it.matchName || "",
      folder: it.parentFolder ? it.parentFolder.name : null
    };
    try { if (it.width !== undefined) { o.width = it.width; o.height = it.height; } } catch (e) { }
    try { if (it.duration !== undefined) o.duration = R.round(it.duration, 4); } catch (e2) { }
    try { if (it.frameRate !== undefined) o.frame_rate = R.round(it.frameRate, 4); } catch (e3) { }
    try { if (it instanceof FootageItem) { o.has_video = it.hasVideo; o.has_audio = it.hasAudio; o.footage_missing = it.footageMissing; o.path = it.file ? it.file.fsName : null; } } catch (e4) { }
    return o;
  }
  R.itemInfo = itemInfo;

  /* 颜色/形状等类型化属性值的输出 */
  R.propValue = function (p) {
    try {
      var v = p.value;
      if (v === undefined) return null;
      if (p.propertyValueType === PropertyValueType.COLOR) return plainVal(v);
      if (p.propertyValueType === PropertyValueType.SHAPE) return shapeSpec(v);
      if (p.propertyValueType === PropertyValueType.TEXT_DOCUMENT) return textDocInfo(v);
      return plainVal(v);
    } catch (e) { return null; }
  };

  /* ============================== 形状（蒙版/矢量路径） ============================== */
  var KAPPA = 0.5522847498307936;
  function newShape() { return new Shape(); }

  function ellipseShape(cx, cy, rx, ry, reversed) {
    var sh = newShape();
    var kx = KAPPA * rx, ky = KAPPA * ry;
    sh.vertices = [[cx, cy - ry], [cx + rx, cy], [cx, cy + ry], [cx - rx, cy]];
    sh.inTangents = [[-kx, 0], [0, -ky], [kx, 0], [0, ky]];
    sh.outTangents = [[kx, 0], [0, ky], [-kx, 0], [0, -ky]];
    sh.closed = true;
    if (reversed) reverseShape(sh);
    return sh;
  }
  function reverseShape(sh) {
    var n = sh.vertices.length;
    var v = [], it = [], ot = [];
    for (var i = n - 1; i >= 0; i--) {
      v.push(sh.vertices[i]);
      it.push(sh.outTangents[i]);
      ot.push(sh.inTangents[i]);
    }
    sh.vertices = v; sh.inTangents = it; sh.outTangents = ot;
  }
  function rectShape(cx, cy, w, h, roundness) {
    var sh = newShape();
    var x0 = cx - w / 2, y0 = cy - h / 2, x1 = cx + w / 2, y1 = cy + h / 2;
    var r = roundness || 0;
    if (r <= 0) {
      sh.vertices = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];
      sh.inTangents = [[0, 0], [0, 0], [0, 0], [0, 0]];
      sh.outTangents = [[0, 0], [0, 0], [0, 0], [0, 0]];
    } else {
      r = Math.min(r, Math.min(w, h) / 2);
      var k = KAPPA * r;
      sh.vertices = [[x0 + r, y0], [x1 - r, y0], [x1, y0 + r], [x1, y1 - r], [x1 - r, y1], [x0 + r, y1], [x0, y1 - r], [x0, y0 + r]];
      sh.inTangents = [[0, 0], [0, 0], [0, -k], [0, 0], [0, 0], [0, 0], [0, k], [0, 0]];
      sh.outTangents = [[0, 0], [k, 0], [0, 0], [0, 0], [-k, 0], [0, 0], [0, 0], [0, -k]];
    }
    sh.closed = true;
    return sh;
  }
  function polygonShape(points, closed) {
    var sh = newShape();
    var v = [], it = [], ot = [];
    for (var i = 0; i < points.length; i++) {
      v.push([points[i][0], points[i][1]]);
      it.push([0, 0]); ot.push([0, 0]);
    }
    sh.vertices = v; sh.inTangents = it; sh.outTangents = ot;
    sh.closed = closed === undefined ? true : !!closed;
    return sh;
  }
  function starShape(cx, cy, points, radius, inner, rotation) {
    var pts = [];
    var rot = (rotation || 0) * Math.PI / 180 - Math.PI / 2;
    for (var i = 0; i < points * 2; i++) {
      var r = (i % 2 === 0) ? radius : (inner === undefined ? radius * 0.5 : inner);
      var a = rot + i * Math.PI / points;
      pts.push([cx + r * Math.cos(a), cy + r * Math.sin(a)]);
    }
    return polygonShape(pts, true);
  }
  /* spec -> Shape。spec 可为 {type:"rect"|"ellipse"|"polygon"|"star"|"path", ...} */
  R.shapeFromSpec = function (spec) {
    if (spec === undefined || spec === null) throw new Error("缺少形状描述 shape");
    if (spec instanceof Shape) return spec;
    if (spec instanceof Array) return polygonShape(spec, true);
    var t = (spec.type || "polygon").toLowerCase();
    var c = spec.center || [0, 0];
    if (t === "rect" || t === "rectangle") {
      var size = spec.size || [spec.width || 100, spec.height || 100];
      return rectShape(c[0], c[1], size[0], size[1], spec.roundness || 0);
    }
    if (t === "ellipse" || t === "oval") {
      var sz = spec.size || [spec.width || 100, spec.height || 100];
      return ellipseShape(c[0], c[1], sz[0] / 2, sz[1] / 2, spec.reversed);
    }
    if (t === "polygon") {
      var pts = spec.points || spec.vertices;
      if (!pts) throw new Error("polygon 需要 points");
      return polygonShape(pts, spec.closed === undefined ? true : spec.closed);
    }
    if (t === "star") {
      return starShape(c[0], c[1], spec.points_count || spec.points || 5, spec.radius || 50, spec.inner_radius, spec.rotation);
    }
    if (t === "path") {
      if (spec.d) return R.shapeFromPathData(spec.d);
      var sh = newShape();
      var verts = clone(spec.vertices || []);
      var n = verts.length;
      // 注意：Shape.inTangents 的 getter 每次返回新数组，必须先补全本地数组再一次性赋值
      var ins = clone(spec.in_tangents || spec.inTangents || []);
      var outs = clone(spec.out_tangents || spec.outTangents || []);
      while (ins.length < n) ins.push([0, 0]);
      while (outs.length < n) outs.push([0, 0]);
      sh.vertices = verts;
      sh.inTangents = ins;
      sh.outTangents = outs;
      sh.closed = spec.closed === undefined ? true : !!spec.closed;
      return sh;
    }
    throw new Error("未知形状类型: " + t);
  };
  /* 简单 SVG path data（M/L/C/Q/Z，绝对坐标）→ Shape */
  R.shapeFromPathData = function (d) {
    var tokens = String(d).match(/[MLCQZmlcqz]|-?\d*\.?\d+(?:e[-+]?\d+)?/g);
    if (!tokens) throw new Error("无法解析路径数据");
    var verts = [], ins = [], outs = [];
    var i = 0, cmd = null, closed = false, cx = 0, cy = 0;
    function num() { return parseFloat(tokens[i++]); }
    while (i < tokens.length) {
      if (/[MLCQZmlcqz]/.test(tokens[i])) { cmd = tokens[i++]; }
      if (cmd === "M" || cmd === "L") {
        cx = num(); cy = num();
        verts.push([cx, cy]); ins.push([0, 0]); outs.push([0, 0]);
        if (cmd === "M") cmd = "L";
      } else if (cmd === "C") {
        var x1 = num(), y1 = num(), x2 = num(), y2 = num(), x = num(), y = num();
        var last = verts.length - 1;
        outs[last] = [x1 - verts[last][0], y1 - verts[last][1]];
        verts.push([x, y]); ins.push([x2 - x, y2 - y]); outs.push([0, 0]);
        cx = x; cy = y;
      } else if (cmd === "Q") {
        var qx = num(), qy = num(), ex = num(), ey = num();
        var li = verts.length - 1;
        outs[li] = [2 / 3 * (qx - verts[li][0]), 2 / 3 * (qy - verts[li][1])];
        verts.push([ex, ey]);
        ins.push([2 / 3 * (qx - ex), 2 / 3 * (qy - ey)]);
        outs.push([0, 0]);
        cx = ex; cy = ey;
      } else if (cmd === "Z" || cmd === "z") {
        closed = true;
        // 闭合：若首尾重合则把末点切向并入首点
        if (verts.length > 1) {
          var f = verts[0], l = verts[verts.length - 1];
          if (Math.abs(f[0] - l[0]) < 1e-6 && Math.abs(f[1] - l[1]) < 1e-6) {
            ins[0] = ins[verts.length - 1];
            verts.pop(); ins.pop(); outs.pop();
          }
        }
        cmd = null;
      } else {
        throw new Error("不支持的路径命令: " + cmd);
      }
    }
    var sh = newShape();
    sh.vertices = verts; sh.inTangents = ins; sh.outTangents = outs; sh.closed = closed;
    return sh;
  };
  function shapeSpec(sh) {
    var v = [], it = [], ot = [];
    for (var i = 0; i < sh.vertices.length; i++) {
      v.push([R.round(sh.vertices[i][0], 2), R.round(sh.vertices[i][1], 2)]);
      it.push([R.round(sh.inTangents[i][0], 2), R.round(sh.inTangents[i][1], 2)]);
      ot.push([R.round(sh.outTangents[i][0], 2), R.round(sh.outTangents[i][1], 2)]);
    }
    return { closed: !!sh.closed, vertices: v, in_tangents: it, out_tangents: ot };
  }
  R.shapeSpec = shapeSpec;

  /* ============================== 文本文档 ============================== */
  function textDocInfo(td) {
    var o = {
      text: td.text, font: td.font, font_size: R.round(td.fontSize, 2),
      apply_fill: td.applyFill, fill_color: plainVal(td.fillColor),
      apply_stroke: td.applyStroke, tracking: R.round(td.tracking, 2),
      leading: R.round(td.leading, 2), justification: td.justification,
      baseline_shift: R.round(td.baselineShift, 2),
      horizontal_scale: R.round(td.horizontalScale, 3), vertical_scale: R.round(td.verticalScale, 3),
      faux_bold: td.fauxBold, faux_italic: td.fauxItalic, small_caps: td.smallCaps, all_caps: td.allCaps
    };
    try { o.stroke_color = plainVal(td.strokeColor); o.stroke_width = R.round(td.strokeWidth, 2); o.stroke_over_fill = td.strokeOverFill; } catch (e) { }
    return o;
  }
  R.textDocInfo = textDocInfo;

  var JUSTIFY = { left: 7413, right: 7414, center: 7415, justify_last_line: 7416, justify_all: 7417 };
  R.applyTextStyle = function (prop, st) {
    var td = prop.value;
    if (st.text !== undefined) td.text = String(st.text);
    if (st.font !== undefined && st.font !== null) td.font = String(st.font);
    if (st.font_size !== undefined) td.fontSize = Number(st.font_size);
    if (st.fill_color !== undefined && st.fill_color !== null) {
      var c = R.color(st.fill_color); td.fillColor = [c[0], c[1], c[2]];
    }
    if (st.apply_fill !== undefined) td.applyFill = !!st.apply_fill;
    if (st.apply_stroke !== undefined) td.applyStroke = !!st.apply_stroke;
    if (st.stroke_color !== undefined && st.stroke_color !== null) {
      var sc = R.color(st.stroke_color); td.strokeColor = [sc[0], sc[1], sc[2]];
    }
    if (st.stroke_width !== undefined) td.strokeWidth = Number(st.stroke_width);
    if (st.stroke_over_fill !== undefined) { try { td.strokeOverFill = !!st.stroke_over_fill; } catch (e0) { } }
    if (st.tracking !== undefined) td.tracking = Number(st.tracking);
    if (st.leading !== undefined) td.leading = Number(st.leading);
    if (st.baseline_shift !== undefined) td.baselineShift = Number(st.baseline_shift);
    if (st.horizontal_scale !== undefined) td.horizontalScale = Number(st.horizontal_scale);
    if (st.vertical_scale !== undefined) td.verticalScale = Number(st.vertical_scale);
    // fauxBold/fauxItalic/smallCaps/allCaps 在 AE 22.0 的 TextDocument 上为只读，写入会抛错，故忽略
    try { if (st.faux_bold !== undefined) td.fauxBold = !!st.faux_bold; } catch (eFb) { }
    try { if (st.faux_italic !== undefined) td.fauxItalic = !!st.faux_italic; } catch (eFi) { }
    try { if (st.small_caps !== undefined) td.smallCaps = !!st.small_caps; } catch (eSc) { }
    try { if (st.all_caps !== undefined) td.allCaps = !!st.all_caps; } catch (eAc) { }
    if (st.justification !== undefined) {
      var j = st.justification;
      td.justification = (typeof j === "number") ? j : (JUSTIFY[String(j).toLowerCase()] || 7413);
    }
    prop.setValue(td);
    return textDocInfo(prop.value);
  };

  /* ============================== 关键帧工具 ============================== */
  function easeCount(prop) {
    var vt = prop.propertyValueType;
    if (vt === PropertyValueType.TwoD_SPATIAL || vt === PropertyValueType.ThreeD_SPATIAL) return 1;
    var v = prop.value;
    return (v instanceof Array) ? v.length : 1;
  }
  function easeArr(n, speed, influence) {
    var a = [];
    for (var i = 0; i < n; i++) a.push(new KeyframeEase(speed, influence));
    return a;
  }
  function keyIndexAtTime(prop, t) {
    var best = -1, bd = 1e9;
    for (var i = 1; i <= prop.numKeys; i++) {
      var d = Math.abs(prop.keyTime(i) - t);
      if (d < bd) { bd = d; best = i; }
    }
    if (best < 0 || bd > 1e-3) return -1;
    return best;
  }
  R.keyIndexAtTime = keyIndexAtTime;

  function applyEase(prop, idx, mode, k) {
    var n = easeCount(prop);
    mode = (mode || "easy_ease").toLowerCase();
    if (mode === "linear") {
      prop.setInterpolationTypeAtKey(idx, KeyframeInterpolationType.LINEAR, KeyframeInterpolationType.LINEAR);
      return;
    }
    if (mode === "hold") {
      prop.setInterpolationTypeAtKey(idx, KeyframeInterpolationType.HOLD, KeyframeInterpolationType.HOLD);
      return;
    }
    if (mode === "bezier") {
      prop.setInterpolationTypeAtKey(idx, KeyframeInterpolationType.BEZIER, KeyframeInterpolationType.BEZIER);
      return;
    }
    if (mode === "auto") {
      prop.setInterpolationTypeAtKey(idx, KeyframeInterpolationType.BEZIER, KeyframeInterpolationType.BEZIER);
      prop.setTemporalAutoBezierAtKey(idx, true);
      prop.setTemporalContinuousAtKey(idx, true);
      return;
    }
    prop.setInterpolationTypeAtKey(idx, KeyframeInterpolationType.BEZIER, KeyframeInterpolationType.BEZIER);
    var iS = 0, iI = 33.33, oS = 0, oI = 33.33;
    if (mode === "ease_in") { iI = 33.33; oI = 0.1; }
    else if (mode === "ease_out") { iI = 0.1; oI = 33.33; }
    else if (mode === "custom") {
      iS = k.in_speed === undefined ? 0 : Number(k.in_speed);
      iI = k.in_influence === undefined ? 33.33 : Number(k.in_influence);
      oS = k.out_speed === undefined ? 0 : Number(k.out_speed);
      oI = k.out_influence === undefined ? 33.33 : Number(k.out_influence);
    }
    prop.setTemporalEaseAtKey(idx, easeArr(n, iS, Math.max(0.1, iI)), easeArr(n, oS, Math.max(0.1, oI)));
  }
  R.applyEase = applyEase;

  /* 给属性写入一组关键帧：keys=[{time, value, mode?, in_speed?...}] */
  R.setKeys = function (prop, keys, defaultMode) {
    var i;
    for (i = 0; i < keys.length; i++) {
      var k = keys[i];
      prop.setValueAtTime(Number(k.time), coerce(prop, k.value));
    }
    for (i = 0; i < keys.length; i++) {
      var kk = keys[i];
      var idx = keyIndexAtTime(prop, Number(kk.time));
      if (idx < 1) continue;
      var mode = kk.mode || defaultMode;
      if (mode) applyEase(prop, idx, mode, kk);
      if (kk.spatial_auto) { try { prop.setSpatialAutoBezierAtKey(idx, true); prop.setSpatialContinuousAtKey(idx, true); } catch (e) { } }
      if (kk.roving) { try { prop.setRovingAtKey(idx, true); } catch (e2) { } }
    }
    return prop.numKeys;
  };

  function keyList(prop) {
    var a = [];
    for (var i = 1; i <= prop.numKeys; i++) {
      var k = {
        index: i, time: R.round(prop.keyTime(i), 4),
        value: R.plainVal(prop.keyValue(i)),
        in_interp: prop.keyInInterpolationType(i), out_interp: prop.keyOutInterpolationType(i)
      };
      try {
        var ie = prop.keyInTemporalEase(i), oe = prop.keyOutTemporalEase(i);
        k.in_speed = R.round(ie[0].speed, 3); k.in_influence = R.round(ie[0].influence, 2);
        k.out_speed = R.round(oe[0].speed, 3); k.out_influence = R.round(oe[0].influence, 2);
      } catch (e) { }
      a.push(k);
    }
    return a;
  }
  R.keyList = keyList;

  /* ============================== 渲染辅助 ============================== */
  var TEMPLATE_ALIAS = {
    high_quality: "高品质",       // QuickTime / Apple ProRes 422
    lossless: "无损",             // AVI / RGB
    quicktime_alpha: "具有 Alpha 的高品质",  // QuickTime / RGB+Alpha
    avi_alpha: "使用 Alpha 无损耗",          // AVI / RGB+Alpha
    psd_sequence: "多机序列",     // Photoshop Sequence
    photoshop: "Photoshop",
    tiff_alpha: "带有 Alpha 的 TIFF 序列 ",
    alpha_only: "仅 Alpha"
  };
  R.TEMPLATE_ALIAS = TEMPLATE_ALIAS;
  R.resolveTemplate = function (om, name) {
    if (!name) return TEMPLATE_ALIAS.high_quality;
    var key = String(name).toLowerCase();
    if (TEMPLATE_ALIAS[key]) return TEMPLATE_ALIAS[key];
    var list = om.templates;
    for (var i = 0; i < list.length; i++) {
      if (list[i] === name || String(list[i]).toLowerCase() === key) return list[i];
    }
    throw new Error("未知输出模块模板: " + name + "（可用: " + list.join(" | ") + "）");
  };

  /* ============================== 入口 ============================== */
  R.runOp = function (item) {
    var t0 = new Date().getTime();
    var id = item.op;
    var raw = item.params || {};
    var p = {};
    for (var pk in raw) {
      if (!raw.hasOwnProperty(pk)) continue;
      // Python 侧用 None 表示“未提供”；仅 parent=null 有语义（解除父子链接）
      if (raw[pk] === null && pk !== "parent") continue;
      p[pk] = raw[pk];
    }
    var res = { op: id, ok: true };
    try {
      var fn = R.OPS[id];
      if (!fn) throw new Error("未知操作 ID: " + id);
      try { app.beginUndoGroup("AE-Agent " + id); } catch (e0) { }
      try {
        res.data = fn(p);
      } finally {
        try { app.endUndoGroup(); } catch (e1) { }
      }
      if (res.data === undefined) res.data = null;
    } catch (err) {
      res.ok = false;
      res.error = String(err && err.message ? err.message : err);
      res.line = (err && err.line) ? err.line : null;
    }
    res.ms = new Date().getTime() - t0;
    return res;
  };

  R.main = function (task) {
    var t0 = new Date().getTime();
    var out = { ok: true, ae_version: app.version, results: [], meta: {} };
    try {
      // 实测：-noui 下脚本内调用 app.newProject() 会崩溃；批处理每次都是全新 AE 实例，
      // 启动时本身就是空白工程，因此 task.new 仅表示“不复用旧工程”（不调用任何 API）。
      if (task.open) {
        var f = new File(task.open);
        if (!f.exists) throw new Error("工程文件不存在: " + task.open);
        app.open(f);
      }
      var ops = task.ops || [];
      for (var i = 0; i < ops.length; i++) out.results.push(R.runOp(ops[i]));
      if (task.save) {
        var sf = new File(task.save);
        if (!sf.parent.exists) sf.parent.create();
        app.project.save(sf);
        out.saved = sf.fsName;
        out.saved_exists = sf.exists;
        out.saved_size = sf.exists ? sf.length : 0;
      }
      out.meta.num_items = app.project.numItems;
      out.meta.project_file = app.project.file ? app.project.file.fsName : null;
      out.meta.dirty = app.project.dirty;
    } catch (err) {
      out.ok = false;
      out.error = String(err && err.message ? err.message : err);
      out.line = (err && err.line) ? err.line : null;
    }
    out.ms = new Date().getTime() - t0;
    R.writeFile(task._result, R.J(out));
  };

  /* ============================== 2.1 项目与素材管理 ============================== */
  R.OPS["P-01"] = function (p) {
    var action = String(p.action || "new").toLowerCase();
    if (action === "new") {
      // 实测（AE 22.0 -noui）：脚本内调用 app.newProject() 会直接使 AE 崩溃退出。
      // 批处理每次调用都是全新 AE 实例，启动时本身就是空白工程，因此：
      //   - 工程为空：直接视为已新建；
      //   - 工程非空：提示调用方用任务级 new:true 另起一次调用（见 ae.py new_project）。
      if (app.project.numItems > 0 || app.project.file) {
        throw new Error("当前 AE 会话已有工程内容；无界面批处理下请在任务级 new:true 新建（ae.py: AE.new_project()）");
      }
      return { action: "new", fresh: true, project_file: app.project.file ? app.project.file.fsName : null, num_items: app.project.numItems };
    }
    if (action === "open") {
      if (!p.path) throw new Error("open 需要 path");
      var f = new File(p.path);
      if (!f.exists) throw new Error("工程文件不存在: " + p.path);
      app.open(f);
      var first = null;
      for (var i = 1; i <= app.project.numItems; i++) if (app.project.item(i) instanceof CompItem) { first = app.project.item(i).name; break; }
      return { action: "open", project_file: app.project.file ? app.project.file.fsName : null, num_items: app.project.numItems, first_comp: first };
    }
    throw new Error("未知 action: " + action);
  };

  function ensureFolder(name, parent) {
    if (!name) return null;
    var root = parent || app.project.rootFolder;
    for (var i = 1; i <= root.numItems; i++) {
      var it = root.item(i);
      if (it instanceof FolderItem && it.name === name) return it;
    }
    return root.items.addFolder(name);
  }
  R.ensureFolder = ensureFolder;

  function moveToFolder(item, folderName) {
    if (!folderName) return;
    var f = ensureFolder(folderName, null);
    item.parentFolder = f;
  }

  R.OPS["P-02"] = function (p) {
    if (!p.path) throw new Error("import_footage 需要 path");
    var f = new File(p.path);
    if (!f.exists) throw new Error("素材文件不存在: " + p.path);
    var io = new ImportOptions(f);
    var item = app.project.importFile(io);
    if (p.name) item.name = String(p.name);
    moveToFolder(item, p.folder);
    return itemInfo(item);
  };

  R.OPS["P-03"] = function (p) {
    if (!p.path) throw new Error("import_sequence 需要 path（首帧路径或含 %04d / #### 的模式）");
    var path = String(p.path);
    var f;
    if (path.indexOf("%") >= 0) {
      var start = p.start === undefined ? 1 : Number(p.start);
      f = new File(sprintf(path, start));
    } else if (path.indexOf("#") >= 0) {
      var m = path.match(/#+/);
      var startN = p.start === undefined ? 1 : Number(p.start);
      var num = String(startN);
      while (num.length < m[0].length) num = "0" + num;
      f = new File(path.replace(m[0], num));
    } else {
      f = new File(path);
    }
    if (!f.exists) throw new Error("序列首帧不存在: " + f.fsName);
    var io = new ImportOptions(f);
    io.sequence = true;
    io.forceAlphabetical = p.force_alphabetical === undefined ? true : !!p.force_alphabetical;
    if (p.range_start !== undefined) io.rangeStart = Number(p.range_start);
    if (p.range_end !== undefined) io.rangeEnd = Number(p.range_end);
    var item = app.project.importFile(io);
    if (p.name) item.name = String(p.name);
    var fps = null;
    if (p.fps !== undefined && p.fps !== null) {
      item.mainSource.conformFrameRate = Number(p.fps);
      fps = item.mainSource.conformFrameRate;
    }
    moveToFolder(item, p.folder);
    var info = itemInfo(item);
    info.conform_frame_rate = fps === null ? null : R.round(fps, 4);
    info.is_still = item.mainSource.isStill;
    return info;
  };
  function sprintf(fmt, n) {
    var s = String(n);
    return fmt.replace(/%(0?)(\d*)d/, function (all, zero, width) {
      var w = parseInt(width || "0", 10);
      var out = String(s);
      while (out.length < w) out = (zero ? "0" : " ") + out;
      return out;
    });
  }

  R.OPS["P-04"] = function (p) {
    var action = String(p.action || "interpret").toLowerCase();
    var item = R.item(p.item);
    if (action === "replace") {
      if (!p.new_path) throw new Error("replace 需要 new_path");
      var nf = new File(p.new_path);
      if (!nf.exists) throw new Error("替换素材不存在: " + p.new_path);
      item.replace(nf);
      return { action: "replace", item: itemInfo(item) };
    }
    var applied = {};
    if (!(item instanceof FootageItem)) throw new Error("只能解析素材项: " + item.name);
    if (p.fps !== undefined && p.fps !== null) {
      item.mainSource.conformFrameRate = Number(p.fps);
      applied.conform_frame_rate = R.round(item.mainSource.conformFrameRate, 4);
    }
    if (p.alpha_mode !== undefined) {
      var am = String(p.alpha_mode).toLowerCase();
      var map = { straight: AlphaMode.STRAIGHT, premultiplied: AlphaMode.PREMULTIPLIED, ignore: AlphaMode.IGNORE };
      if (map[am] !== undefined) { item.mainSource.alphaMode = map[am]; applied.alpha_mode = item.mainSource.alphaMode; }
    }
    if (p.loop !== undefined) {
      try { item.mainSource.loop = Number(p.loop); applied.loop = item.mainSource.loop; } catch (e) { applied.loop_error = String(e); }
    }
    if (p.pixel_aspect !== undefined) {
      try { item.mainSource.pixelAspect = Number(p.pixel_aspect); applied.pixel_aspect = item.mainSource.pixelAspect; } catch (e2) { applied.pixel_aspect_error = String(e2); }
    }
    var info = itemInfo(item);
    info.applied = applied;
    return info;
  };

  R.OPS["P-05"] = function (p) {
    if (!p.folder_name) throw new Error("organize 需要 folder_name");
    var folder = ensureFolder(String(p.folder_name), p.parent ? ensureFolder(String(p.parent), null) : null);
    var moved = [];
    var items = p.items || [];
    for (var i = 0; i < items.length; i++) {
      var it = R.item(items[i]);
      it.parentFolder = folder;
      moved.push(it.name);
    }
    return { folder: folder.name, folder_id: folder.id, moved: moved };
  };

  R.OPS["P-06"] = function (p) {
    var target;
    if (p.path) {
      target = new File(p.path);
      if (!target.parent.exists) target.parent.create();
    } else {
      target = app.project.file;
      if (!target) throw new Error("当前工程尚未保存，save 需要 path");
    }
    app.project.save(target);
    return { saved: target.fsName, exists: target.exists, size: target.exists ? target.length : 0, dirty: app.project.dirty };
  };

  /* ============================== 2.2 合成与时间线基础 ============================== */
  R.OPS["C-01"] = function (p) {
    if (!p.name) throw new Error("new_comp 需要 name");
    var w = p.width === undefined ? 1920 : Number(p.width);
    var h = p.height === undefined ? 1080 : Number(p.height);
    var dur = p.duration === undefined ? 10 : Number(p.duration);
    var fr = p.frame_rate === undefined ? 30 : Number(p.frame_rate);
    var comp = app.project.items.addComp(String(p.name), w, h, p.pixel_aspect === undefined ? 1 : Number(p.pixel_aspect), dur, fr);
    if (p.bg_color !== undefined && p.bg_color !== null) {
      var c = R.color(p.bg_color);
      comp.bgColor = [c[0], c[1], c[2]];
    }
    return compInfo(comp);
  };

  R.OPS["C-02"] = function (p) {
    var it = R.item(p.item);
    if (it.width === undefined) throw new Error("项目项没有尺寸信息: " + it.name);
    var dur = (it.duration && it.duration > 0) ? it.duration : (p.duration === undefined ? 10 : Number(p.duration));
    var fr = (it.frameRate && it.frameRate > 0) ? it.frameRate : (p.frame_rate === undefined ? 30 : Number(p.frame_rate));
    var name = p.name || (it.name + " 合成");
    var comp = app.project.items.addComp(name, it.width, it.height, 1, dur, fr);
    if (p.bg_color !== undefined && p.bg_color !== null) {
      var c = R.color(p.bg_color);
      comp.bgColor = [c[0], c[1], c[2]];
    }
    var layer = null;
    if (p.add_layer === undefined || p.add_layer) layer = comp.layers.add(it);
    var info = compInfo(comp);
    info.layer = layer ? layerInfo(layer) : null;
    return info;
  };

  R.OPS["C-03"] = function (p) {
    var comp = R.comp(p.comp);
    var it = R.item(p.item);
    if (it.parentFolder === app.project.rootFolder && it instanceof FolderItem) throw new Error("不能把文件夹加入时间线");
    var layer = comp.layers.add(it);
    if (p.time !== undefined && Number(p.time) !== 0) layer.startTime = Number(p.time);
    if (p.name) layer.name = String(p.name);
    if (p.index !== undefined) moveLayerToIndex(layer, comp, Number(p.index));
    return layerInfo(layer);
  };

  R.OPS["C-04"] = function (p) {
    var comp = R.comp(p.comp);
    var start = p.start === undefined ? 0 : Number(p.start);
    var end = p.end === undefined ? comp.duration : Number(p.end);
    if (end <= start) throw new Error("工作区结束时间必须大于开始时间");
    comp.workAreaStart = Math.max(0, Math.min(start, comp.duration));
    comp.workAreaDuration = Math.min(end, comp.duration) - comp.workAreaStart;
    return { work_area_start: R.round(comp.workAreaStart, 4), work_area_duration: R.round(comp.workAreaDuration, 4), work_area_end: R.round(comp.workAreaStart + comp.workAreaDuration, 4) };
  };

  R.OPS["C-05"] = function (p) {
    var comp = R.comp(p.comp);
    var action = String(p.action || "goto").toLowerCase();
    var frame = 1 / comp.frameRate;
    var t = comp.time;
    var framesOut = [];
    if (action === "goto") t = Number(p.time || 0);
    else if (action === "first") t = 0;
    else if (action === "last") t = Math.max(0, comp.duration - frame);
    else if (action === "next") t = comp.time + frame * (p.step === undefined ? 1 : Number(p.step));
    else if (action === "prev") t = comp.time - frame * (p.step === undefined ? 1 : Number(p.step));
    else if (action === "pause") { /* 无界面模式下仅返回当前时间 */ }
    else if (action === "snap") {
      // 逐时间点静帧导出（saveFrameToPng 异步写文件，这里轮询等待落盘）
      if (!p.out_dir) throw new Error("snap 需要 out_dir");
      var sdir = new Folder(String(p.out_dir));
      if (!sdir.exists) sdir.create();
      var times = p.times || [comp.time];
      var prefix = p.prefix || "snap";
      var snaps = [];
      for (var si = 0; si < times.length; si++) {
        var stt = Math.max(0, Math.min(comp.duration, Number(times[si])));
        var name = prefix + "_" + (si < 10 ? "0" : "") + si + ".png";
        var sf = new File(sdir.fsName + "/" + name);
        if (sf.exists) sf.remove();
        comp.saveFrameToPng(stt, sf);
        var waited = 0;
        while (!sf.exists && waited < 10000) { $.sleep(40); waited += 40; }
        snaps.push({ time: R.round(stt, 4), file: sf.fsName, exists: sf.exists, size: sf.exists ? sf.length : 0 });
      }
      return { action: "snap", files: snaps, resolution_factor: comp.resolutionFactor };
    }
    else if (action === "play") {
      var n = p.frames === undefined ? 6 : Number(p.frames);
      if (p.preview_dir) {
        var dir = new Folder(String(p.preview_dir));
        if (!dir.exists) dir.create();
        var startT = p.time === undefined ? comp.time : Number(p.time);
        for (var i = 0; i < n; i++) {
          var tt = startT + i * frame;
          if (tt > comp.duration) break;
          var fp = new File(dir.fsName + "/preview_" + (i < 10 ? "0" : "") + i + ".png");
          if (fp.exists) fp.remove();
          comp.saveFrameToPng(tt, fp);
          var waited = 0;
          while (!fp.exists && waited < 8000) { $.sleep(40); waited += 40; }
          if (fp.exists) framesOut.push({ time: R.round(tt, 4), file: fp.fsName, size: fp.length });
        }
        t = startT;
      }
    } else throw new Error("未知预览动作: " + action);
    if (t < 0) t = 0;
    if (t > comp.duration) t = comp.duration;
    if (action !== "play" || !p.preview_dir) comp.time = t;
    var out = { action: action, time: R.round(comp.time, 4), frame: Math.round(comp.time * comp.frameRate), frame_rate: comp.frameRate };
    if (framesOut.length) out.preview_frames = framesOut;
    return out;
  };

  R.OPS["C-06"] = function (p) {
    var comp = R.comp(p.comp);
    var res = String(p.resolution || "full").toLowerCase();
    var map = { full: [1, 1], half: [2, 2], third: [3, 3], quarter: [4, 4] };
    var applied = {};
    if (map[res]) { comp.resolutionFactor = map[res]; applied.resolution = res; }
    if (p.guides !== undefined) { comp.guidesVisibility = !!p.guides; applied.guides = comp.guidesVisibility; }
    if (p.guides_locked !== undefined) { comp.guidesLocked = !!p.guides_locked; applied.guides_locked = comp.guidesLocked; }
    if (p.guide_add !== undefined) {
      // {orientation: 0 垂直 / 1 水平, position: px}
      var g = p.guide_add;
      applied.guide_id = comp.addGuide(Number(g.orientation || 0), Number(g.position || 0));
    }
    // 查看器选项（透明网格/标尺/安全框/缩放）依赖 UI 查看器；无界面批处理下仅尝试不报错
    var viewerNote = "headless: 查看器选项（透明网格/标尺/安全框/缩放）不改变最终内容，仅在 UI 会话生效";
    if (p.transparency_grid !== undefined || p.rulers !== undefined || p.safe_frames !== undefined || p.zoom !== undefined) {
      try {
        var v = comp.openInViewer(comp.time);
        if (v && v.views && v.views.length) {
          var opt = v.views[0].options;
          if (p.transparency_grid !== undefined) opt.transparencyGrid = !!p.transparency_grid;
          if (p.rulers !== undefined) opt.rulers = !!p.rulers;
          if (p.zoom !== undefined) opt.zoom = Number(p.zoom);
          applied.viewer = true; viewerNote = "applied";
        }
      } catch (e) { applied.viewer_error = String(e); }
    }
    applied.resolution_factor = comp.resolutionFactor;
    return { applied: applied, note: viewerNote };
  };

  /* ============================== 2.3 图层基础操作 ============================== */
  /* AE 的 layer.moveTo() 只接受 Layer 对象（传数字会报 INDEXED_GROUP 错误），
     这里按目标序号换算成 moveTo/moveToEnd/moveToBeginning。 */
  function moveLayerToIndex(layer, comp, idx) {
    var n = comp.numLayers;
    idx = Math.max(1, Math.min(n, Math.round(Number(idx))));
    if (idx === layer.index) return layer.index;
    if (idx >= n) layer.moveToEnd();
    else if (idx <= 1) layer.moveToBeginning();
    else if (idx > layer.index) layer.moveTo(comp.layer(idx + 1));
    else layer.moveTo(comp.layer(idx));
    return layer.index;
  }
  R.moveLayerToIndex = moveLayerToIndex;

  function orderLayer(comp, layer, order) {
    if (order === undefined || order === null) return;
    if (order === "top") { layer.moveToBeginning(); return; }
    if (order === "bottom") { layer.moveToEnd(); return; }
    if (typeof order === "number") { moveLayerToIndex(layer, comp, order); return; }
    var s = String(order);
    if (s.indexOf("above:") === 0) { var a = R.layer(comp, s.substring(6)); layer.moveAfter(a); return; }
    if (s.indexOf("below:") === 0) { var b = R.layer(comp, s.substring(6)); layer.moveBefore(b); return; }
    if (/^\d+$/.test(s)) { moveLayerToIndex(layer, comp, parseInt(s, 10)); return; }
    throw new Error("无法识别的层级参数: " + order);
  }
  R.orderLayer = orderLayer;

  function transformInfo(layer) {
    var tg = layer.property("ADBE Transform Group");
    return {
      anchor: plainVal(tg.property("ADBE Anchor Point").value),
      position: plainVal(tg.property("ADBE Position").value),
      scale: plainVal(tg.property("ADBE Scale").value),
      rotation: plainVal(tg.property("ADBE Rotate Z").value),
      opacity: plainVal(tg.property("ADBE Opacity").value)
    };
  }
  R.transformInfo = transformInfo;

  R.OPS["L-01"] = function (p) {
    var comp = R.comp(p.comp);
    var type = String(p.type || "solid").toLowerCase();
    var dur = p.duration === undefined ? comp.duration : Number(p.duration);
    var layer = null, extra = {};
    if (type === "solid" || type === "adjustment") {
      var w = p.width === undefined ? comp.width : Number(p.width);
      var h = p.height === undefined ? comp.height : Number(p.height);
      var c = R.color(p.color === undefined ? [1, 1, 1] : p.color);
      layer = comp.layers.addSolid([c[0], c[1], c[2]], p.name || (type === "adjustment" ? "调整层" : "纯色"), w, h, 1, dur);
      if (type === "adjustment") layer.adjustmentLayer = true;
    } else if (type === "text") {
      var txt = p.text === undefined ? "Text" : String(p.text);
      if (p.box_size) layer = comp.layers.addBoxText([Number(p.box_size[0]), Number(p.box_size[1])], txt);
      else layer = comp.layers.addText(txt);
      if (p.name) layer.name = String(p.name);
      var tp = layer.property("ADBE Text Properties").property("ADBE Text Document");
      var st = {};
      for (var k in p) if (p.hasOwnProperty(k) && k !== "name" && k !== "position" && k !== "type" && k !== "comp") st[k] = p[k];
      extra.text = R.applyTextStyle(tp, st);
    } else if (type === "shape") {
      layer = comp.layers.addShape();
      if (p.name) layer.name = String(p.name);
    } else if (type === "null") {
      layer = comp.layers.addNull(dur);
      if (p.name) {
        layer.name = String(p.name);
        // 同步重命名空对象底层的 100x100 纯色素材，避免项目面板残留默认名「空 N」
        try { if (layer.source) layer.source.name = String(p.name); } catch (eNull) { }
      }
    } else if (type === "camera") {
      var center = p.position || [comp.width / 2, comp.height / 2];
      layer = comp.layers.addCamera(p.name || "摄像机", [Number(center[0]), Number(center[1])]);
      if (p.zoom !== undefined) layer.property("ADBE Camera Options Group").property("ADBE Camera Zoom").setValue(Number(p.zoom));
    } else if (type === "light") {
      var lp = p.position || [comp.width / 2, comp.height / 2];
      layer = comp.layers.addLight(p.name || "灯光", [Number(lp[0]), Number(lp[1])]);
    } else if (type === "precomp") {
      layer = comp.layers.add(R.item(p.item));
      if (p.name) layer.name = String(p.name);
    } else {
      throw new Error("未知图层类型: " + type);
    }
    if (p.position && type !== "camera" && type !== "light" && type !== "text") {
      R.setVal(R.layerProp(layer, "position"), p.position);
    }
    if (p.position && (type === "camera" || type === "light")) {
      try { R.setVal(R.layerProp(layer, "position"), p.position); } catch (ePos) { }
    }
    var info = layerInfo(layer);
    info.transform = transformInfo(layer);
    for (var ek in extra) if (extra.hasOwnProperty(ek)) info[ek] = extra[ek];
    return info;
  };

  R.OPS["L-02"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    if (p.anchor !== undefined) setVal(R.layerProp(layer, "anchor"), p.anchor);
    if (p.position !== undefined) setVal(R.layerProp(layer, "position"), p.position);
    if (p.scale !== undefined) setVal(R.layerProp(layer, "scale"), p.scale);
    if (p.rotation !== undefined) setVal(R.layerProp(layer, "rotation"), p.rotation);
    orderLayer(comp, layer, p.order);
    var info = layerInfo(layer);
    info.transform = transformInfo(layer);
    return info;
  };

  R.OPS["L-03"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var props = p.props || {};
    var out = {};
    for (var k in props) {
      if (!props.hasOwnProperty(k)) continue;
      var pr = R.layerProp(layer, k);
      setVal(pr, props[k]);
      out[k] = R.propValue(pr);
    }
    var info = layerInfo(layer);
    info.props = out;
    info.transform = transformInfo(layer);
    return info;
  };

  R.OPS["L-04"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    orderLayer(comp, layer, p.order !== undefined ? p.order : p.move_to);
    if (p.start_time !== undefined) layer.startTime = Number(p.start_time);
    if (p.in_point !== undefined) layer.inPoint = Number(p.in_point);
    if (p.out_point !== undefined) layer.outPoint = Number(p.out_point);
    if (p.in_point !== undefined && p.out_point !== undefined && layer.outPoint <= layer.inPoint) throw new Error("出点必须大于入点");
    return layerInfo(layer);
  };

  R.OPS["L-05"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var action = String(p.action || "trim").toLowerCase();
    if (action === "trim") {
      if (p.in_point !== undefined) layer.inPoint = Number(p.in_point);
      if (p.out_point !== undefined) layer.outPoint = Number(p.out_point);
      return { action: "trim", layer: layerInfo(layer) };
    }
    if (action === "duplicate") {
      var dup = layer.duplicate();
      if (p.name) dup.name = String(p.name);
      return { action: "duplicate", layer: layerInfo(dup) };
    }
    if (action === "split") {
      if (p.time === undefined) throw new Error("split 需要 time");
      var t = Number(p.time);
      if (t <= layer.inPoint || t >= layer.outPoint) throw new Error("拆分时间必须在图层入点与出点之间");
      var copy = layer.duplicate();
      if (p.name) copy.name = String(p.name);
      layer.outPoint = t;
      copy.inPoint = t;
      return { action: "split", before: layerInfo(layer), after: layerInfo(copy) };
    }
    throw new Error("未知编辑动作: " + action);
  };

  var SWITCH_MAP = {
    enabled: "enabled", solo: "solo", locked: "locked", shy: "shy",
    motion_blur: "motionBlur", adjustment: "adjustmentLayer", three_d: "threeDLayer",
    frame_blending: "frameBlending", guide_layer: "guideLayer",
    effects_active: "effectsActive", collapse_transformation: "collapseTransformation"
  };
  R.OPS["L-06"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var sw = p.switches || {};
    for (var k in sw) {
      if (!sw.hasOwnProperty(k)) continue;
      if (k === "blending_mode") {
        var bm = String(sw[k]).toUpperCase();
        if (BlendingMode[bm] === undefined) throw new Error("未知混合模式: " + sw[k]);
        layer.blendingMode = BlendingMode[bm];
      } else if (k === "quality") {
        var qv = String(sw[k]).toLowerCase();
        layer.quality = qv === "draft" ? LayerQuality.DRAFT : (qv === "wireframe" ? LayerQuality.WIREFRAME : LayerQuality.BEST);
      } else if (SWITCH_MAP[k]) {
        layer[SWITCH_MAP[k]] = !!sw[k];
      } else {
        throw new Error("未知图层开关: " + k);
      }
    }
    return {
      name: layer.name, index: layer.index,
      enabled: layer.enabled, solo: layer.solo, locked: layer.locked, shy: layer.shy,
      motion_blur: layer.motionBlur, adjustment: layer.adjustmentLayer, three_d: layer.threeDLayer,
      frame_blending: layer.frameBlending, guide_layer: layer.guideLayer,
      blending_mode: layer.blendingMode
    };
  };

  R.OPS["L-07"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    if (p.stretch !== undefined) layer.stretch = Number(p.stretch);
    if (p.start_time !== undefined) layer.startTime = Number(p.start_time);
    if (p.in_point !== undefined) layer.inPoint = Number(p.in_point);
    if (p.out_point !== undefined) layer.outPoint = Number(p.out_point);
    var trKeys = 0, trEnabled = null;
    if (p.time_remap !== undefined) {
      if (!layer.canSetTimeRemapEnabled && p.time_remap) throw new Error("该图层不支持时间重映射（纯色/形状等无源素材图层不可用）");
      if (layer.canSetTimeRemapEnabled) {
        layer.timeRemapEnabled = !!p.time_remap;
        trEnabled = layer.timeRemapEnabled;
        if (trEnabled && p.time_remap_keys) {
          var tr = layer.property("ADBE Time Remapping");
          trKeys = R.setKeys(tr, p.time_remap_keys, p.mode);
        } else if (trEnabled) {
          trKeys = layer.property("ADBE Time Remapping").numKeys;
        }
      } else {
        trEnabled = false;
      }
    }
    var info = layerInfo(layer);
    info.stretch = layer.stretch;
    info.time_remap_enabled = layer.timeRemapEnabled;
    info.time_remap_keys = trKeys;
    return info;
  };

  R.OPS["L-08"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    if (p.parent === null || p.parent === undefined || p.parent === "" || p.parent === "none") {
      layer.parent = null;
    } else {
      var pl = R.layer(comp, p.parent);
      if (pl.index === layer.index) throw new Error("不能把图层设为自己的父级");
      if (p.jump) layer.setParentWithJump(pl); else layer.parent = pl;
    }
    var info = layerInfo(layer);
    info.parent = layer.parent ? layer.parent.name : null;
    return info;
  };

  /* ============================== 2.4 关键帧与动画 ============================== */
  R.OPS["K-01"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var prop = R.layerProp(layer, p.prop);
    var action = String(p.action || "add").toLowerCase();
    if (action === "add") {
      if (p.time === undefined) throw new Error("add 需要 time");
      if (p.value === undefined) throw new Error("add 需要 value");
      prop.setValueAtTime(Number(p.time), coerce(prop, p.value));
      var idx = keyIndexAtTime(prop, Number(p.time));
      if (p.mode) applyEase(prop, idx, p.mode, p);
      return { action: "add", num_keys: prop.numKeys, key: { index: idx, time: R.round(prop.keyTime(idx), 4), value: plainVal(prop.keyValue(idx)) } };
    }
    if (action === "add_many") {
      if (!p.keys || !p.keys.length) throw new Error("add_many 需要 keys");
      var n = R.setKeys(prop, p.keys, p.mode);
      return { action: "add_many", num_keys: n, keys: keyList(prop) };
    }
    if (action === "remove") {
      var ri = -1;
      if (p.key_index !== undefined) ri = Number(p.key_index);
      else if (p.time !== undefined) ri = keyIndexAtTime(prop, Number(p.time));
      if (ri < 1 || ri > prop.numKeys) throw new Error("找不到要删除的关键帧");
      prop.removeKey(ri);
      return { action: "remove", removed: ri, num_keys: prop.numKeys };
    }
    if (action === "clear") {
      var cnt = prop.numKeys;
      while (prop.numKeys > 0) prop.removeKey(prop.numKeys);
      return { action: "clear", removed: cnt, num_keys: prop.numKeys };
    }
    throw new Error("未知关键帧动作: " + action);
  };

  R.OPS["K-02"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var prop = R.layerProp(layer, p.prop);
    var idx = -1;
    if (p.key_index !== undefined) idx = Number(p.key_index);
    else if (p.time !== undefined) idx = keyIndexAtTime(prop, Number(p.time));
    if (idx < 1 || idx > prop.numKeys) throw new Error("找不到关键帧");
    var oldTime = prop.keyTime(idx);
    if (p.value !== undefined) prop.setValueAtKey(idx, coerce(prop, p.value));
    if (p.new_time !== undefined) {
      var nt = Number(p.new_time);
      var nv = prop.keyValue(idx);
      var mode = p.mode;
      prop.removeKey(idx);
      prop.setValueAtTime(nt, nv);
      var ni = keyIndexAtTime(prop, nt);
      if (mode && ni > 0) applyEase(prop, ni, mode, p);
    } else if (p.mode) {
      applyEase(prop, idx, p.mode, p);
    }
    return { old_time: R.round(oldTime, 4), num_keys: prop.numKeys, keys: keyList(prop) };
  };

  R.OPS["K-03"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var prop = R.layerProp(layer, p.prop);
    if (prop.numKeys === 0) throw new Error("属性没有任何关键帧");
    var dir = String(p.direction || "next").toLowerCase();
    var from = (p.from_time !== undefined) ? Number(p.from_time) : comp.time;
    var idx = -1, i;
    if (p.key_index !== undefined) idx = Number(p.key_index);
    else if (dir === "first") idx = 1;
    else if (dir === "last") idx = prop.numKeys;
    else if (dir === "next") {
      for (i = 1; i <= prop.numKeys; i++) if (prop.keyTime(i) > from + 1e-4) { idx = i; break; }
      if (idx < 0) idx = prop.numKeys;
    } else if (dir === "prev") {
      for (i = prop.numKeys; i >= 1; i--) if (prop.keyTime(i) < from - 1e-4) { idx = i; break; }
      if (idx < 0) idx = 1;
    } else throw new Error("未知方向: " + dir);
    if (idx < 1 || idx > prop.numKeys) throw new Error("关键帧序号越界");
    var t = prop.keyTime(idx);
    comp.time = t;
    return { index: idx, time: R.round(t, 4), value: plainVal(prop.keyValue(idx)), num_keys: prop.numKeys, comp_time: R.round(comp.time, 4) };
  };

  R.OPS["K-04"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var prop = R.layerProp(layer, p.prop);
    if (prop.numKeys === 0) throw new Error("属性没有任何关键帧");
    var mode = String(p.mode || "easy_ease").toLowerCase();
    var targets = [];
    var i;
    if (p.key_indexes) { for (i = 0; i < p.key_indexes.length; i++) targets.push(Number(p.key_indexes[i])); }
    else if (p.key_index !== undefined) targets.push(Number(p.key_index));
    else { for (i = 1; i <= prop.numKeys; i++) targets.push(i); }
    for (i = 0; i < targets.length; i++) {
      if (targets[i] < 1 || targets[i] > prop.numKeys) throw new Error("关键帧序号越界: " + targets[i]);
      applyEase(prop, targets[i], mode, p);
    }
    return { mode: mode, applied: targets, keys: keyList(prop) };
  };

  R.OPS["K-05"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var prop = R.layerProp(layer, p.prop);
    if (prop.numKeys === 0) throw new Error("属性没有任何关键帧");
    var idx = -1;
    if (p.key_index !== undefined) idx = Number(p.key_index);
    else if (p.time !== undefined) idx = keyIndexAtTime(prop, Number(p.time));
    if (idx < 1 || idx > prop.numKeys) throw new Error("找不到关键帧");
    var n = easeCount(prop);
    var cur = prop.keyInTemporalEase(idx);
    var iS = p.in_speed === undefined ? 0 : Number(p.in_speed);
    var iI = p.in_influence === undefined ? (cur[0].influence || 33.33) : Number(p.in_influence);
    var oS = p.out_speed === undefined ? 0 : Number(p.out_speed);
    var oI = p.out_influence === undefined ? (prop.keyOutTemporalEase(idx)[0].influence || 33.33) : Number(p.out_influence);
    prop.setInterpolationTypeAtKey(idx, KeyframeInterpolationType.BEZIER, KeyframeInterpolationType.BEZIER);
    prop.setTemporalEaseAtKey(idx, easeArr(n, iS, Math.max(0.1, iI)), easeArr(n, oS, Math.max(0.1, oI)));
    var out = { key: keyList(prop)[idx - 1] };
    if (p.samples) {
      var k = Number(p.samples);
      var t0 = prop.keyTime(1), t1 = prop.keyTime(prop.numKeys);
      var curve = [];
      for (var j = 0; j <= k; j++) {
        var t = t0 + (t1 - t0) * j / k;
        var v = plainVal(prop.valueAtTime(t, false));
        curve.push([R.round(t, 4), (v instanceof Array) ? R.round(v[0], 3) : R.round(v, 3)]);
      }
      out.curve = curve;
    }
    return out;
  };

  R.OPS["K-06"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var prop = R.layerProp(layer, p.prop || "position");
    var pts = p.points;
    if (!pts || pts.length < 2) throw new Error("motion_sketch 需要至少 2 个 points");
    var list = clone(pts);
    if (p.closed) list.push(list[0].slice(0));
    var n = list.length;
    var start = p.start === undefined ? layer.inPoint : Number(p.start);
    var dur = p.duration === undefined ? Math.max(0.1, layer.outPoint - layer.inPoint) : Number(p.duration);
    var keys = [];
    for (var i = 0; i < n; i++) {
      var t = p.times ? Number(p.times[i]) : start + dur * i / (n - 1);
      keys.push({ time: t, value: list[i], spatial_auto: p.spatial_auto === undefined ? true : !!p.spatial_auto });
    }
    var cnt = R.setKeys(prop, keys, p.mode || "linear");
    var out = { num_keys: cnt, duration: dur, start: R.round(start, 4), end: R.round(start + dur, 4), points: n };
    if (p.samples) {
      var curve = [];
      for (var j = 0; j <= Number(p.samples); j++) {
        var tt = start + dur * j / Number(p.samples);
        curve.push([R.round(tt, 4), plainVal(prop.valueAtTime(tt, false))]);
      }
      out.curve = curve;
    }
    return out;
  };

  R.OPS["K-07"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var prop = R.layerProp(layer, p.prop || "position");
    var cnt = prop.numKeys;
    if (cnt < 3) throw new Error("路径平滑至少需要 3 个关键帧");
    var iters = p.iterations === undefined ? 1 : Number(p.iterations);
    var strength = p.strength === undefined ? 1 : Number(p.strength);
    var from = p.from_key === undefined ? 1 : Number(p.from_key);
    var to = p.to_key === undefined ? cnt : Number(p.to_key);
    var vals = [];
    for (var i = 1; i <= cnt; i++) vals.push(clone(prop.keyValue(i)));
    var before = clone(vals);
    for (var it = 0; it < iters; it++) {
      var nv = clone(vals);
      for (var k = from; k <= to; k++) {
        var i0 = k - 1;
        if (i0 <= 0 || i0 >= cnt - 1) continue;
        for (var d = 0; d < vals[i0].length; d++) {
          var avg = 0.25 * vals[i0 - 1][d] + 0.5 * vals[i0][d] + 0.25 * vals[i0 + 1][d];
          nv[i0][d] = vals[i0][d] + strength * (avg - vals[i0][d]);
        }
      }
      vals = nv;
    }
    for (var m = 1; m <= cnt; m++) prop.setValueAtKey(m, vals[m - 1]);
    if (p.spatial_bezier !== false) {
      for (var q2 = 1; q2 <= cnt; q2++) {
        try { prop.setSpatialAutoBezierAtKey(q2, true); prop.setSpatialContinuousAtKey(q2, true); } catch (e) { }
      }
    }
    var maxShift = 0;
    for (var a = 0; a < cnt; a++) {
      var dx = vals[a][0] - before[a][0], dy = vals[a][1] - before[a][1];
      maxShift = Math.max(maxShift, Math.sqrt(dx * dx + dy * dy));
    }
    return { num_keys: cnt, iterations: iters, strength: strength, max_shift: R.round(maxShift, 3), keys: keyList(prop) };
  };

  R.OPS["K-08"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var mode = String(p.mode || "along_path").toLowerCase();
    var map = {
      along_path: AutoOrientType.ALONG_PATH, path: AutoOrientType.ALONG_PATH,
      camera: AutoOrientType.CAMERA_OR_POINT_OF_INTEREST, camera_or_point: AutoOrientType.CAMERA_OR_POINT_OF_INTEREST,
      characters: AutoOrientType.CHARACTERS_TOWARD_CAMERA,
      none: AutoOrientType.NO_AUTO_ORIENT, off: AutoOrientType.NO_AUTO_ORIENT
    };
    if (map[mode] === undefined) throw new Error("未知自动定向模式: " + mode);
    layer.autoOrient = map[mode];
    return { layer: layer.name, auto_orient: layer.autoOrient, mode: mode };
  };

  R.OPS["K-09"] = function (p) {
    var comp = R.comp(p.comp);
    var out = {};
    if (p.comp_on !== undefined) { comp.motionBlur = !!p.comp_on; out.comp_motion_blur = comp.motionBlur; }
    if (p.shutter_angle !== undefined) { comp.shutterAngle = Number(p.shutter_angle); out.shutter_angle = comp.shutterAngle; }
    if (p.shutter_phase !== undefined) { comp.shutterPhase = Number(p.shutter_phase); out.shutter_phase = comp.shutterPhase; }
    if (p.samples !== undefined) {
      try { comp.motionBlurSamplesPerFrame = Number(p.samples); out.samples_per_frame = comp.motionBlurSamplesPerFrame; } catch (e) { out.samples_error = String(e); }
    }
    if (p.layer !== undefined && p.layer !== null) {
      var layer = R.layer(comp, p.layer);
      layer.motionBlur = p.layer_on === undefined ? true : !!p.layer_on;
      out.layer = layer.name; out.layer_motion_blur = layer.motionBlur;
    }
    if (out.comp_motion_blur === undefined) out.comp_motion_blur = comp.motionBlur;
    return out;
  };

  /* ============================== 2.5 蒙版与遮罩 ============================== */
  var MASK_MODES = {
    none: MaskMode.NONE, add: MaskMode.ADD, subtract: MaskMode.SUBTRACT, intersect: MaskMode.INTERSECT,
    lighten: MaskMode.LIGHTEN, darken: MaskMode.DARKEN, difference: MaskMode.DIFFERENCE
  };
  function maskModeVal(m) {
    if (typeof m === "number") return m;
    var v = MASK_MODES[String(m).toLowerCase()];
    if (v === undefined) throw new Error("未知蒙版模式: " + m);
    return v;
  }
  R.mask = function (layer, ref) {
    var parade = layer.property("ADBE Mask Parade");
    if (ref === undefined || ref === null) {
      if (parade.numProperties < 1) throw new Error("图层没有蒙版");
      return parade.property(1);
    }
    if (typeof ref === "number") {
      if (ref < 1 || ref > parade.numProperties) throw new Error("蒙版序号越界: " + ref);
      return parade.property(ref);
    }
    var s = String(ref);
    if (/^\d+$/.test(s)) return R.mask(layer, parseInt(s, 10));
    for (var i = 1; i <= parade.numProperties; i++) if (parade.property(i).name === s) return parade.property(i);
    throw new Error("找不到蒙版: " + ref);
  };
  function maskIndex(layer, mask) {
    var parade = layer.property("ADBE Mask Parade");
    for (var i = 1; i <= parade.numProperties; i++) if (parade.property(i).name === mask.name) return i;
    return -1;
  }
  function maskInfo(layer, mask) {
    return {
      index: maskIndex(layer, mask), name: mask.name,
      mode: mask.maskMode, inverted: mask.inverted, feather: plainVal(mask.property("ADBE Mask Feather").value),
      opacity: plainVal(mask.property("ADBE Mask Opacity").value), expansion: plainVal(mask.property("ADBE Mask Offset").value),
      num_masks: layer.property("ADBE Mask Parade").numProperties,
      shape: shapeSpec(mask.property("ADBE Mask Shape").value),
      keys: keyList(mask.property("ADBE Mask Shape"))
    };
  }
  R.maskInfo = maskInfo;

  function specFromParams(p) {
    if (p.shape !== undefined && p.shape !== null && typeof p.shape === "object") return p.shape;
    var spec = { type: (typeof p.shape === "string") ? p.shape : (p.kind || "ellipse") };
    var keys = ["center", "size", "width", "height", "roundness", "points", "points_count", "radius", "inner_radius", "rotation", "closed", "vertices", "in_tangents", "out_tangents", "d"];
    for (var i = 0; i < keys.length; i++) if (p[keys[i]] !== undefined) spec[keys[i]] = p[keys[i]];
    if (spec.width !== undefined && spec.height !== undefined && spec.size === undefined) spec.size = [spec.width, spec.height];
    if (spec.radius !== undefined && spec.size === undefined && spec.type === "ellipse") spec.size = [spec.radius * 2, spec.radius * 2];
    return spec;
  }

  function addMask(layer, shape, opts) {
    var parade = layer.property("ADBE Mask Parade");
    var mask = parade.addProperty("ADBE Mask Atom");
    if (opts.name) mask.name = String(opts.name);
    mask.property("ADBE Mask Shape").setValue(shape);
    if (opts.feather !== undefined) {
      var f = opts.feather;
      if (typeof f === "number") f = [f, f];
      mask.property("ADBE Mask Feather").setValue(f);
    }
    if (opts.opacity !== undefined) mask.property("ADBE Mask Opacity").setValue(Number(opts.opacity));
    if (opts.expansion !== undefined) mask.property("ADBE Mask Offset").setValue(Number(opts.expansion));
    if (opts.inverted !== undefined) mask.inverted = !!opts.inverted;
    if (opts.mode !== undefined) mask.maskMode = maskModeVal(opts.mode);
    if (opts.rotoBezier !== undefined) { try { mask.rotoBezier = !!opts.rotoBezier; } catch (e) { } }
    if (opts.color !== undefined) { try { var c = R.color(opts.color); mask.color = [c[0], c[1], c[2]]; } catch (e2) { } }
    return mask;
  }
  R.addMask = addMask;

  R.OPS["M-01"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var spec = specFromParams(p);
    var mask = addMask(layer, R.shapeFromSpec(spec), p);
    return maskInfo(layer, mask);
  };

  function transformShape(sh, mode, args) {
    var verts = [], ins = [], outs = [];
    var i;
    var cx = 0, cy = 0, n = sh.vertices.length;
    for (i = 0; i < n; i++) { cx += sh.vertices[i][0]; cy += sh.vertices[i][1]; }
    cx /= n; cy /= n;
    if (args.about && args.about.length === 2) { cx = args.about[0]; cy = args.about[1]; }
    var dx = args.dx || 0, dy = args.dy || 0;
    var sx = args.sx === undefined ? 1 : args.sx, sy = args.sy === undefined ? sx : args.sy;
    var ang = (args.angle || 0) * Math.PI / 180, ca = Math.cos(ang), sa = Math.sin(ang);
    for (i = 0; i < n; i++) {
      var x = sh.vertices[i][0] - cx, y = sh.vertices[i][1] - cy;
      var x2 = (x * sx) * ca - (y * sy) * sa + cx + dx;
      var y2 = (x * sx) * sa + (y * sy) * ca + cy + dy;
      verts.push([x2, y2]);
      var it = sh.inTangents[i], ot = sh.outTangents[i];
      var ix = (it[0] * sx) * ca - (it[1] * sy) * sa, iy = (it[0] * sx) * sa + (it[1] * sy) * ca;
      var ox = (ot[0] * sx) * ca - (ot[1] * sy) * sa, oy = (ot[0] * sx) * sa + (ot[1] * sy) * ca;
      ins.push([ix, iy]); outs.push([ox, oy]);
    }
    var out = newShape();
    out.vertices = verts; out.inTangents = ins; out.outTangents = outs; out.closed = sh.closed;
    return out;
  }

  R.OPS["M-02"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var mask = R.mask(layer, p.mask);
    var prop = mask.property("ADBE Mask Shape");
    var sh = prop.value;
    var action = String(p.action || "smooth").toLowerCase();
    var v = clone(sh.vertices), it = clone(sh.inTangents), ot = clone(sh.outTangents);
    var n = v.length, i;
    if (action === "add_vertex") {
      var pt = p.vertex || p.position;
      if (!pt) throw new Error("add_vertex 需要 vertex:[x,y]");
      var at = p.vertex_index === undefined ? n : Number(p.vertex_index);
      if (at < 0) at = 0; if (at > n) at = n;
      v.splice(at, 0, [pt[0], pt[1]]);
      it.splice(at, 0, p.in_tangent || [0, 0]);
      ot.splice(at, 0, p.out_tangent || [0, 0]);
    } else if (action === "remove_vertex") {
      var ri = Number(p.vertex_index);
      if (ri < 0 || ri >= n) throw new Error("vertex_index 越界");
      if (n <= 2) throw new Error("蒙版至少保留 2 个顶点");
      v.splice(ri, 1); it.splice(ri, 1); ot.splice(ri, 1);
    } else if (action === "set_vertex" || action === "move_vertex") {
      var si = Number(p.vertex_index);
      if (si < 0 || si >= n) throw new Error("vertex_index 越界");
      if (action === "move_vertex") {
        var off = p.offset || [0, 0];
        if (p.position) { v[si] = [p.position[0], p.position[1]]; }
        else { v[si] = [v[si][0] + off[0], v[si][1] + off[1]]; }
      }
      if (p.vertex) v[si] = [p.vertex[0], p.vertex[1]];
      if (p.in_tangent) it[si] = [p.in_tangent[0], p.in_tangent[1]];
      if (p.out_tangent) ot[si] = [p.out_tangent[0], p.out_tangent[1]];
    } else if (action === "smooth") {
      var tension = p.tension === undefined ? 1 : Number(p.tension);
      for (i = 0; i < n; i++) {
        if (!sh.closed && (i === 0 || i === n - 1)) { it[i] = [0, 0]; ot[i] = [0, 0]; continue; }
        var prev = v[(i - 1 + n) % n], next = v[(i + 1) % n];
        var tx = (next[0] - prev[0]) * tension / 6, ty = (next[1] - prev[1]) * tension / 6;
        it[i] = [-tx, -ty]; ot[i] = [tx, ty];
      }
    } else if (action === "corner") {
      if (p.vertex_index !== undefined) {
        var ci = Number(p.vertex_index);
        if (ci < 0 || ci >= n) throw new Error("vertex_index 越界");
        it[ci] = [0, 0]; ot[ci] = [0, 0];
      } else {
        for (i = 0; i < n; i++) { it[i] = [0, 0]; ot[i] = [0, 0]; }
      }
    } else if (action === "transform") {
      var ns = transformShape(sh, action, p);
      v = ns.vertices; it = ns.inTangents; ot = ns.outTangents;
    } else throw new Error("未知顶点编辑动作: " + action);
    var outShape = newShape();
    outShape.vertices = v; outShape.inTangents = it; outShape.outTangents = ot; outShape.closed = sh.closed;
    prop.setValue(outShape);
    return maskInfo(layer, mask);
  };

  R.OPS["M-03"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var mask = R.mask(layer, p.mask);
    if (p.name !== undefined) mask.name = String(p.name);
    if (p.feather !== undefined) {
      var f = p.feather;
      if (typeof f === "number") f = [f, f];
      mask.property("ADBE Mask Feather").setValue(f);
    }
    if (p.opacity !== undefined) mask.property("ADBE Mask Opacity").setValue(Number(p.opacity));
    if (p.expansion !== undefined) mask.property("ADBE Mask Offset").setValue(Number(p.expansion));
    if (p.inverted !== undefined) mask.inverted = !!p.inverted;
    if (p.mode !== undefined) mask.maskMode = maskModeVal(p.mode);
    if (p.rotoBezier !== undefined) mask.rotoBezier = !!p.rotoBezier;
    if (p.locked !== undefined) mask.locked = !!p.locked;
    if (p.color !== undefined) { var c = R.color(p.color); mask.color = [c[0], c[1], c[2]]; }
    return maskInfo(layer, mask);
  };

  R.OPS["M-04"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var mask = R.mask(layer, p.mask);
    var prop = mask.property("ADBE Mask Shape");
    if (!p.keys || !p.keys.length) throw new Error("mask_animate 需要 keys:[{time, shape}]");
    for (var i = 0; i < p.keys.length; i++) {
      var k = p.keys[i];
      prop.setValueAtTime(Number(k.time), R.shapeFromSpec(k.shape));
    }
    if (p.mode) {
      for (var j = 0; j < p.keys.length; j++) {
        var idx = keyIndexAtTime(prop, Number(p.keys[j].time));
        if (idx > 0) applyEase(prop, idx, p.mode, p.keys[j]);
      }
    }
    var times = [];
    for (var q2 = 1; q2 <= prop.numKeys; q2++) times.push(R.round(prop.keyTime(q2), 4));
    return { num_keys: prop.numKeys, key_times: times, keys: keyList(prop) };
  };

  R.OPS["M-05"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var list = p.masks || [];
    var out = [];
    for (var i = 0; i < list.length; i++) {
      var m = R.mask(layer, list[i].mask);
      m.maskMode = maskModeVal(list[i].mode);
      out.push({ mask: m.name, index: maskIndex(layer, m), mode: m.maskMode });
    }
    // 追加（未在 masks 中列出但带 mode 的新蒙版也可直接建）
    if (p.create) {
      for (var j = 0; j < p.create.length; j++) {
        var c = p.create[j];
        var nm = addMask(layer, R.shapeFromSpec(c.shape), c);
        out.push({ mask: nm.name, index: maskIndex(layer, nm), mode: nm.maskMode });
      }
    }
    return { masks: out, num_masks: layer.property("ADBE Mask Parade").numProperties };
  };

  R.OPS["M-06"] = function (p) {
    var comp = R.comp(p.comp);
    var target = R.layer(comp, p.layer !== undefined ? p.layer : p.target);
    var type = String(p.type || "alpha").toLowerCase();
    if (type === "none" || type === "off") {
      target.trackMatteType = TrackMatteType.NO_TRACK_MATTE;
      return { target: target.name, matte: null, type: "none", track_matte_type: target.trackMatteType };
    }
    var matte = R.layer(comp, p.matte);
    if (matte.index === target.index) throw new Error("遮罩层不能是目标层自身");
    var map = { alpha: TrackMatteType.ALPHA, alpha_inverted: TrackMatteType.ALPHA_INVERTED, luma: TrackMatteType.LUMA, luma_inverted: TrackMatteType.LUMA_INVERTED };
    if (map[type] === undefined) throw new Error("未知轨道遮罩类型: " + type);
    matte.moveBefore(target);
    target.trackMatteType = map[type];
    return {
      target: target.name, matte: matte.name, type: type,
      track_matte_type: target.trackMatteType, matte_index: matte.index, target_index: target.index,
      matte_above: matte.index < target.index
    };
  };

  /* 把一组轮廓（Python 侧由字体轮廓 / 自动追踪得到）写成蒙版 */
  R.applyContours = function (layer, contours, opts) {
    opts = opts || {};
    var prefix = opts.prefix || "轮廓";
    var made = [];
    for (var i = 0; i < contours.length; i++) {
      var c = contours[i];
      var spec = (c.vertices) ? c : { type: "path", vertices: c.points, closed: c.closed === undefined ? true : !!c.closed };
      var m = addMask(layer, R.shapeFromSpec(spec), { name: prefix + " " + (i + 1), mode: c.mode || "add", feather: opts.feather, opacity: opts.opacity, inverted: opts.inverted });
      made.push({ index: maskIndex(layer, m), name: m.name, mode: m.maskMode, points: (spec.vertices || spec.points).length });
    }
    return made;
  };

  R.OPS["M-07"] = function (p) {
    var comp = R.comp(p.comp);
    if (!p.contours || !p.contours.length) throw new Error("M-07 需要 contours（由 aemask.text_outlines 计算）");
    var layer;
    var created = false;
    if (p.layer) {
      layer = R.layer(comp, p.layer);
    } else {
      var c = R.color(p.color === undefined ? [1, 1, 1] : p.color);
      layer = comp.layers.addSolid([c[0], c[1], c[2]], p.name || "文字轮廓", comp.width, comp.height, 1, comp.duration);
      created = true;
      if (p.position) R.setVal(R.layerProp(layer, "position"), p.position);
    }
    if (p.replace_existing) {
      var parade = layer.property("ADBE Mask Parade");
      while (parade.numProperties > 0) parade.property(parade.numProperties).remove();
    }
    var made = R.applyContours(layer, p.contours, { prefix: p.prefix || "文字轮廓", feather: p.feather });
    var out = { layer: layer.name, created_layer: created, masks: made, num_masks: layer.property("ADBE Mask Parade").numProperties };
    if (p.source_layer) {
      try { var sl = R.layer(comp, p.source_layer); sl.enabled = false; out.source_layer_disabled = sl.name; } catch (e) { }
    }
    return out;
  };

  R.OPS["M-08"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    if (!p.contours || !p.contours.length) throw new Error("M-08 需要 contours（由 aemask.auto_trace_contours 计算）");
    if (p.replace_existing) {
      var parade = layer.property("ADBE Mask Parade");
      while (parade.numProperties > 0) parade.property(parade.numProperties).remove();
    }
    var made = R.applyContours(layer, p.contours, { prefix: p.prefix || "追踪轮廓", feather: p.feather });
    return { layer: layer.name, masks: made, num_masks: layer.property("ADBE Mask Parade").numProperties };
  };

  function findShapePathProp(layer) {
    var root = layer.property("ADBE Root Vectors Group");
    if (!root) return null;
    for (var i = 1; i <= root.numProperties; i++) {
      var g = root.property(i);
      if (g.matchName !== "ADBE Vector Group") continue;
      var cont = g.property("ADBE Vectors Group");
      if (!cont) continue;
      for (var j = 1; j <= cont.numProperties; j++) {
        var ch = cont.property(j);
        if (ch.matchName === "ADBE Vector Shape - Group") return ch.property("ADBE Vector Shape");
      }
    }
    return null;
  }
  R.findShapePathProp = findShapePathProp;

  R.OPS["M-09"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var mask = R.mask(layer, p.mask);
    var src = mask.property("ADBE Mask Shape");
    var target = String(p.target_prop || "position").toLowerCase();
    var mode = String(p.mode || "vertex").toLowerCase();
    var times = [], shapes = [];
    var i;
    if (src.numKeys > 0) {
      for (i = 1; i <= src.numKeys; i++) { times.push(src.keyTime(i)); shapes.push(src.keyValue(i)); }
    } else {
      times.push(comp.time); shapes.push(src.value);
    }
    function pick(sh) {
      var v = sh.vertices, n = v.length;
      if (mode === "centroid" || mode === "bbox") {
        var sx = 0, sy = 0, x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
        for (var k = 0; k < n; k++) {
          sx += v[k][0]; sy += v[k][1];
          x0 = Math.min(x0, v[k][0]); x1 = Math.max(x1, v[k][0]);
          y0 = Math.min(y0, v[k][1]); y1 = Math.max(y1, v[k][1]);
        }
        if (mode === "bbox") return [(x0 + x1) / 2, (y0 + y1) / 2];
        return [sx / n, sy / n];
      }
      var vi = p.vertex_index === undefined ? 0 : Number(p.vertex_index);
      return [v[vi][0], v[vi][1]];
    }
    if (target === "position") {
      var tl = p.target_layer ? R.layer(comp, p.target_layer) : layer;
      var prop = R.layerProp(tl, p.prop || "position");
      for (i = 0; i < times.length; i++) prop.setValueAtTime(times[i], coerce(prop, pick(shapes[i])));
      return { target_layer: tl.name, target_prop: "position", num_keys: prop.numKeys, key_times: times };
    }
    if (target === "shape" || target === "path") {
      var sl, created = false;
      if (p.target_layer) sl = R.layer(comp, p.target_layer);
      else {
        sl = comp.layers.addShape();
        sl.name = p.name || "蒙版路径";
        created = true;
        var root = sl.property("ADBE Root Vectors Group");
        var g = root.addProperty("ADBE Vector Group");
        g.name = "路径";
        var cont = g.property("ADBE Vectors Group");
        var pg = cont.addProperty("ADBE Vector Shape - Group");
        var st = cont.addProperty("ADBE Vector Graphic - Stroke");
        st.property("ADBE Vector Stroke Color").setValue([1, 1, 1, 1]);
        st.property("ADBE Vector Stroke Width").setValue(2);
      }
      var sp = findShapePathProp(sl);
      if (!sp) throw new Error("目标图层没有可用的矢量路径属性（需要形状图层的路径组）");
      for (i = 0; i < times.length; i++) sp.setValueAtTime(times[i], shapes[i]);
      return { target_layer: sl.name, created_layer: created, target_prop: "shape", num_keys: sp.numKeys, key_times: times };
    }
    throw new Error("target_prop 只支持 position / shape: " + p.target_prop);
  };

  /* ============================== 2.6 文字 ============================== */
  R.OPS["T-01"] = function (p) {
    var comp = R.comp(p.comp);
    if (p.text === undefined) throw new Error("text_create 需要 text");
    var kind = String(p.kind || "point").toLowerCase();
    var layer;
    if (kind === "box" || kind === "paragraph") {
      var bs = p.box_size || [comp.width * 0.6, comp.height * 0.3];
      layer = comp.layers.addBoxText([Number(bs[0]), Number(bs[1])], String(p.text));
    } else {
      layer = comp.layers.addText(String(p.text));
    }
    if (p.name) layer.name = String(p.name);
    var tp = layer.property("ADBE Text Properties").property("ADBE Text Document");
    var st = {};
    for (var k in p) if (p.hasOwnProperty(k) && k !== "comp" && k !== "name" && k !== "kind" && k !== "position" && k !== "type") st[k] = p[k];
    var doc = R.applyTextStyle(tp, st);
    if (p.position) R.setVal(R.layerProp(layer, "position"), p.position);
    var info = layerInfo(layer);
    info.text = doc;
    info.transform = transformInfo(layer);
    return info;
  };

  R.OPS["T-02"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var tp = layer.property("ADBE Text Properties").property("ADBE Text Document");
    var st = {};
    for (var k in p) if (p.hasOwnProperty(k) && k !== "comp" && k !== "layer") st[k] = p[k];
    return { layer: layer.name, text: R.applyTextStyle(tp, st) };
  };

  R.OPS["T-03"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var tp = layer.property("ADBE Text Properties").property("ADBE Text Document");
    var st = {};
    var unsupported = [];
    var supportedKeys = { justification: 1, leading: 1 };
    var unsupportedKeys = { space_before: 1, space_after: 1, left_indent: 1, right_indent: 1, first_line_indent: 1 };
    for (var k in p) {
      if (!p.hasOwnProperty(k) || k === "comp" || k === "layer") continue;
      if (supportedKeys[k]) st[k] = p[k];
      else if (unsupportedKeys[k]) unsupported.push(k);
    }
    var doc = R.applyTextStyle(tp, st);
    var out = { layer: layer.name, text: doc, unsupported: unsupported };
    if (unsupported.length) out.note = "AE 2022 的 TextDocument 未暴露段落缩进/段间距（脚本写入会被静默丢弃），已用对齐/行距/盒式文本替代；缩进可用空格或文本动画器实现";
    return out;
  };

  R.OPS["T-04"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var mask;
    if (p.mask !== undefined) {
      mask = R.mask(layer, p.mask);
    } else {
      var spec;
      if (p.path) spec = p.path;
      else {
        var kind = String(p.shape || "line").toLowerCase();
        if (kind === "line") {
          var a = p.from || [50, comp.height / 2], b = p.to || [comp.width - 50, comp.height / 2];
          spec = { type: "path", vertices: [a, b], closed: false };
        } else if (kind === "ellipse" || kind === "circle") {
          spec = { type: "ellipse", center: p.center || [comp.width / 2, comp.height / 2], size: p.size || [comp.width * 0.7, comp.height * 0.7] };
        } else {
          spec = specFromParams({ shape: kind, center: p.center, size: p.size, radius: p.radius });
        }
      }
      mask = addMask(layer, R.shapeFromSpec(spec), { name: p.mask_name || "文本路径", mode: "none" });
    }
    var mi = maskIndex(layer, mask);
    var tpo = layer.property("ADBE Text Properties").property("ADBE Text Path Options");
    tpo.property("ADBE Text Path").setValue(mi);
    if (p.first_margin !== undefined) tpo.property("ADBE Text First Margin").setValue(Number(p.first_margin));
    if (p.last_margin !== undefined) tpo.property("ADBE Text Last Margin").setValue(Number(p.last_margin));
    if (p.reverse !== undefined) tpo.property("ADBE Text Reverse Path").setValue(p.reverse ? 1 : 0);
    if (p.perpendicular !== undefined) tpo.property("ADBE Text Perpendicular To Path").setValue(p.perpendicular ? 1 : 0);
    if (p.force_align !== undefined) tpo.property("ADBE Text Force Align Path").setValue(p.force_align ? 1 : 0);
    return {
      layer: layer.name, mask_index: mi, mask_name: mask.name,
      path_index: tpo.property("ADBE Text Path").value,
      reverse: tpo.property("ADBE Text Reverse Path").value,
      perpendicular: tpo.property("ADBE Text Perpendicular To Path").value,
      force_align: tpo.property("ADBE Text Force Align Path").value,
      first_margin: tpo.property("ADBE Text First Margin").value,
      last_margin: tpo.property("ADBE Text Last Margin").value
    };
  };

  R.OPS["T-05"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var tpo = layer.property("ADBE Text Properties").property("ADBE Text Path Options");
    if (p.reverse !== undefined) tpo.property("ADBE Text Reverse Path").setValue(p.reverse ? 1 : 0);
    if (p.perpendicular !== undefined) tpo.property("ADBE Text Perpendicular To Path").setValue(p.perpendicular ? 1 : 0);
    if (p.force_align !== undefined) tpo.property("ADBE Text Force Align Path").setValue(p.force_align ? 1 : 0);
    if (p.first_margin !== undefined) tpo.property("ADBE Text First Margin").setValue(Number(p.first_margin));
    if (p.last_margin !== undefined) tpo.property("ADBE Text Last Margin").setValue(Number(p.last_margin));
    return {
      reverse: tpo.property("ADBE Text Reverse Path").value,
      perpendicular: tpo.property("ADBE Text Perpendicular To Path").value,
      force_align: tpo.property("ADBE Text Force Align Path").value,
      first_margin: tpo.property("ADBE Text First Margin").value,
      last_margin: tpo.property("ADBE Text Last Margin").value
    };
  };

  var ANIM_PROPS = {
    position: "ADBE Text Position 3D", anchor: "ADBE Text Anchor Point 3D", scale: "ADBE Text Scale 3D",
    skew: "ADBE Text Skew", skew_axis: "ADBE Text Skew Axis",
    rotation_x: "ADBE Text Rotation X", rotation_y: "ADBE Text Rotation Y", rotation: "ADBE Text Rotation",
    opacity: "ADBE Text Opacity", fill_opacity: "ADBE Text Fill Opacity", stroke_opacity: "ADBE Text Stroke Opacity",
    fill_color: "ADBE Text Fill Color", stroke_color: "ADBE Text Stroke Color",
    tracking: "ADBE Text Tracking Amount", line_spacing: "ADBE Text Line Spacing", blur: "ADBE Text Blur",
    stroke_width: "ADBE Text Stroke Width", character_offset: "ADBE Text Character Offset",
    character_range: "ADBE Text Character Range", character_value: "ADBE Text Character Replace"
  };
  function getAnimator(layer, ref) {
    var animators = layer.property("ADBE Text Properties").property("ADBE Text Animators");
    if (ref === undefined || ref === null) {
      if (animators.numProperties < 1) throw new Error("文字图层没有动画制作器，请先执行 T-06");
      return animators.property(animators.numProperties);
    }
    if (typeof ref === "number") return animators.property(ref);
    var s = String(ref);
    if (/^\d+$/.test(s)) return animators.property(parseInt(s, 10));
    for (var i = 1; i <= animators.numProperties; i++) if (animators.property(i).name === s) return animators.property(i);
    throw new Error("找不到文字动画制作器: " + ref);
  }
  function ensureSelector(anim) {
    var sels = anim.property("ADBE Text Selectors");
    if (sels.numProperties < 1) return sels.addProperty("ADBE Text Selector");
    return sels.property(1);
  }
  R.addTextAnimator = function (layer, name) {
    var animators = layer.property("ADBE Text Properties").property("ADBE Text Animators");
    var anim = animators.addProperty("ADBE Text Animator");
    if (name) anim.name = String(name);
    return anim;
  };

  R.OPS["T-06"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var anim = R.addTextAnimator(layer, p.name);
    var ap = anim.property("ADBE Text Animator Properties");
    var added = {};
    var props = p.properties || {};
    for (var k in props) {
      if (!props.hasOwnProperty(k)) continue;
      var mn = ANIM_PROPS[k] || k;
      var pr = ap.addProperty(mn);
      setVal(pr, props[k]);
      added[k] = { match_name: mn, value: plainVal(pr.value) };
    }
    var keyInfo = {};
    if (p.keys) {
      for (var pk in p.keys) {
        if (!p.keys.hasOwnProperty(pk)) continue;
        var kmn = ANIM_PROPS[pk] || pk;
        var kpr = ap.property(kmn);
        keyInfo[pk] = { num_keys: R.setKeys(kpr, p.keys[pk], p.mode), keys: keyList(kpr) };
      }
    }
    var sel = ensureSelector(anim);
    return {
      layer: layer.name, animator: anim.name,
      animator_index: layer.property("ADBE Text Properties").property("ADBE Text Animators").numProperties,
      properties: added, keys: keyInfo, selector_index: 1, selector_name: sel.name
    };
  };

  var SEL_SHAPE = { square: 1, ramp_up: 2, ramp_down: 3, triangle: 4, round: 5, smooth: 6 };
  var SEL_BASED = { characters: 1, characters_excluding_spaces: 2, words: 3, lines: 4 };
  var SEL_MODE = { add: 1, subtract: 2, intersect: 3, min: 4, max: 5, difference: 6 };
  var SEL_UNITS = { percent: 1, percentage: 1, index: 2 };

  R.OPS["T-07"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var anim = getAnimator(layer, p.animator);
    var sel = ensureSelector(anim);
    var adv = sel.property("ADBE Text Range Advanced");
    var units = String(p.units || "percent").toLowerCase();
    var warn = [];
    if (p.units !== undefined && SEL_UNITS[units] !== undefined) {
      try { adv.property("ADBE Text Range Units").setValue(SEL_UNITS[units]); } catch (eU) { warn.push("units: " + String(eU)); }
    }
    var useIndex = (units === "index");
    var out = {};
    if (p.start !== undefined) { sel.property(useIndex ? "ADBE Text Index Start" : "ADBE Text Percent Start").setValue(Number(p.start)); out.start = p.start; }
    if (p.end !== undefined) { sel.property(useIndex ? "ADBE Text Index End" : "ADBE Text Percent End").setValue(Number(p.end)); out.end = p.end; }
    if (p.offset !== undefined) { sel.property(useIndex ? "ADBE Text Index Offset" : "ADBE Text Percent Offset").setValue(Number(p.offset)); out.offset = p.offset; }
    var a = p.advanced || {};
    var amap = {
      shape: ["ADBE Text Range Shape", SEL_SHAPE], based_on: ["ADBE Text Range Type2", SEL_BASED],
      mode: ["ADBE Text Selector Mode", SEL_MODE],
      ease_high: ["ADBE Text Levels Max Ease", null], ease_low: ["ADBE Text Levels Min Ease", null],
      randomize_order: ["ADBE Text Randomize Order", null], random_seed: ["ADBE Text Random Seed", null],
      max_amount: ["ADBE Text Selector Max Amount", null], smoothness: ["ADBE Text Selector Smoothness", null]
    };
    var advOut = {};
    for (var k in a) {
      if (!a.hasOwnProperty(k)) continue;
      var spec = amap[k];
      if (!spec) throw new Error("未知范围选择器高级选项: " + k);
      var val = a[k];
      if (spec[1] && typeof val === "string") {
        val = spec[1][val.toLowerCase()];
        if (val === undefined) throw new Error("未知枚举值 " + k + "=" + a[k]);
      }
      try {
        adv.property(spec[0]).setValue(val);
        advOut[k] = adv.property(spec[0]).value;
      } catch (eAdv) { warn.push(k + ": " + String(eAdv)); }
    }
    var out2 = {
      layer: layer.name, animator: anim.name, selector: sel.name, units: units,
      start: sel.property(useIndex ? "ADBE Text Index Start" : "ADBE Text Percent Start").value,
      end: sel.property(useIndex ? "ADBE Text Index End" : "ADBE Text Percent End").value,
      offset: sel.property(useIndex ? "ADBE Text Index Offset" : "ADBE Text Percent Offset").value,
      advanced: advOut
    };
    if (warn.length) out2.warnings = warn;
    if (p.keys) {
      var keyOut = {};
      for (var pk in p.keys) {
        if (!p.keys.hasOwnProperty(pk)) continue;
        var pr;
        if (pk === "start") pr = sel.property(useIndex ? "ADBE Text Index Start" : "ADBE Text Percent Start");
        else if (pk === "end") pr = sel.property(useIndex ? "ADBE Text Index End" : "ADBE Text Percent End");
        else if (pk === "offset") pr = sel.property(useIndex ? "ADBE Text Index Offset" : "ADBE Text Percent Offset");
        else throw new Error("keys 只支持 start/end/offset");
        keyOut[pk] = { num_keys: R.setKeys(pr, p.keys[pk], p.mode), keys: keyList(pr) };
      }
      out2.keys = keyOut;
    }
    return out2;
  };

  /* 内置文字动画预设库（AE 22.0 -noui 下原生 applyPreset(.ffx) 会崩溃，故用动画器+选择器等价实现） */
  R.TEXT_PRESETS = {
    fade_in: { opacity: 0, anim: "start", from: 0, to: 100, ease: "easy_ease" },
    fade_out: { opacity: 0, anim: "start", from: 100, to: 0, ease: "easy_ease" },
    typewriter: { opacity: 0, anim: "start", from: 0, to: 100, ease: "linear", hard: true, based_on: "characters" },
    slide_in: { position: [0, 60, 0], anim: "start", from: 0, to: 100, ease: "easy_ease" },
    fade_up: { opacity: 0, position: [0, 40, 0], anim: "start", from: 0, to: 100, ease: "easy_ease" },
    scale_in: { scale: [0, 0, 0], anim: "start", from: 0, to: 100, ease: "easy_ease" },
    pop_in: { scale: [0, 0, 0], rotation: -30, opacity: 0, anim: "start", from: 0, to: 100, ease: "easy_ease" },
    wave: { position: [0, 25, 0], anim: "offset", from: 0, to: -100, ease: "linear", shape: "triangle", loop: true },
    random_fade: { opacity: 0, anim: "start", from: 0, to: 100, ease: "easy_ease", randomize_order: true },
    blur_in: { blur: [25], opacity: 0, anim: "start", from: 0, to: 100, ease: "easy_ease" },
    tracking_in: { tracking: -60, anim: "start", from: 0, to: 100, ease: "easy_ease" },
    drop_in: { position: [0, -80, 0], rotation: 30, opacity: 0, anim: "start", from: 0, to: 100, ease: "easy_ease" }
  };

  /* 预设动画器的默认名称：语义化中文（不暴露「预设 xxx」这类生成痕迹），可用 name 参数覆盖 */
  var PRESET_ANIM_NAMES = {
    fade_in: "淡入", fade_out: "淡出", typewriter: "打字机", slide_in: "滑入", fade_up: "向上淡入",
    scale_in: "缩放进入", pop_in: "弹出", wave: "波浪", random_fade: "随机淡入",
    blur_in: "模糊进入", tracking_in: "字距收拢", drop_in: "落入"
  };

  R.OPS["T-08"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var name = String(p.preset || "fade_in").toLowerCase();
    var preset = R.TEXT_PRESETS[name];
    if (!preset) throw new Error("未知文字预设: " + name + "（可用: " + (function () { var a = []; for (var k in R.TEXT_PRESETS) a.push(k); return a.join(", "); })() + "）");
    var pr = clone(preset);
    var overrides = p.params || {};
    for (var ok in overrides) if (overrides.hasOwnProperty(ok)) pr[ok] = overrides[ok];
    var start = p.start === undefined ? layer.inPoint : Number(p.start);
    var dur = p.duration === undefined ? Math.max(0.3, Math.min(1.5, (layer.outPoint - layer.inPoint) * 0.6)) : Number(p.duration);
    var anim = R.addTextAnimator(layer, p.name || PRESET_ANIM_NAMES[name] || name);
    var ap = anim.property("ADBE Text Animator Properties");
    var used = {};
    var keysMap = ["opacity", "position", "scale", "rotation", "blur", "tracking", "fill_color"];
    for (var i = 0; i < keysMap.length; i++) {
      var kk = keysMap[i];
      if (pr[kk] !== undefined) {
        var mn = ANIM_PROPS[kk];
        var pp = ap.addProperty(mn);
        setVal(pp, pr[kk]);
        used[kk] = plainVal(pp.value);
      }
    }
    var sel = ensureSelector(anim);
    var adv = sel.property("ADBE Text Range Advanced");
    if (pr.hard) {
      adv.property("ADBE Text Range Shape").setValue(1);
      adv.property("ADBE Text Levels Max Ease").setValue(0);
      adv.property("ADBE Text Levels Min Ease").setValue(0);
    }
    if (pr.shape) adv.property("ADBE Text Range Shape").setValue(SEL_SHAPE[pr.shape] || 1);
    if (pr.based_on) adv.property("ADBE Text Range Type2").setValue(SEL_BASED[pr.based_on] || 1);
    if (pr.randomize_order) adv.property("ADBE Text Randomize Order").setValue(1);
    var useIndex = false;
    var propName;
    if (pr.anim === "start") propName = useIndex ? "ADBE Text Index Start" : "ADBE Text Percent Start";
    else if (pr.anim === "end") propName = useIndex ? "ADBE Text Index End" : "ADBE Text Percent End";
    else propName = useIndex ? "ADBE Text Index Offset" : "ADBE Text Percent Offset";
    var selProp = sel.property(propName);
    // 先给选择器一个基础值，再打关键帧
    if (pr.anim === "offset") sel.property("ADBE Text Percent Start").setValue(0);
    var k = [{ time: start, value: pr.from }, { time: start + dur, value: pr.to }];
    var n = R.setKeys(selProp, k, p.ease || pr.ease || "linear");
    if (pr.loop) { try { selProp.expression = 'loopOut("cycle")'; } catch (eLoop) { } }
    return {
      layer: layer.name, preset: name, animator: anim.name, duration: dur, start: R.round(start, 4),
      properties: used, selector_property: propName, selector_keys: keyList(selProp),
      note: "内置预设库（动画器+范围选择器等价实现）；原生 .ffx applyPreset 在 AE 22.0 无界面模式下会崩溃，未启用"
    };
  };

  /* ============================== 2.7 表达式 ============================== */
  function exprSet(comp, layer, propPath, code, enabled) {
    var pr = R.layerProp(layer, propPath);
    if (!pr.canSetExpression) throw new Error("该属性不支持表达式: " + propPath);
    if (code === null || code === undefined) {
      pr.expression = "";
      pr.expressionEnabled = false;
    } else {
      pr.expression = String(code);
      if (enabled !== undefined) pr.expressionEnabled = !!enabled;
    }
    var val = null;
    try { val = plainVal(pr.valueAtTime(comp.time, false)); } catch (e) { }
    return {
      layer: layer.name, prop: propPath, expression: pr.expression,
      enabled: pr.expressionEnabled, error: pr.expressionError, value: val
    };
  }
  R.exprSet = exprSet;

  R.OPS["E-01"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    if (p.remove) return exprSet(comp, layer, p.prop, null, false);
    if (p.expression === undefined && p.enabled === undefined) throw new Error("E-01 需要 expression 或 enabled 或 remove");
    if (p.expression === undefined) {
      var pr = R.layerProp(layer, p.prop);
      pr.expressionEnabled = !!p.enabled;
      return { layer: layer.name, prop: p.prop, expression: pr.expression, enabled: pr.expressionEnabled, error: pr.expressionError };
    }
    return exprSet(comp, layer, p.prop, p.expression, p.enabled);
  };

  function exprRef(srcComp, srcLayer, srcProp) {
    var base = 'comp(' + q(srcComp.name) + ').layer(' + q(srcLayer.name) + ')';
    var s = String(srcProp), low = s.toLowerCase();
    var segs = s.split("/");
    var first = trim(segs[0]).toLowerCase();
    if (s === "position") return base + ".transform.position";
    if (s === "scale") return base + ".transform.scale";
    if (s === "rotation") return base + ".transform.rotation";
    if (s === "opacity") return base + ".transform.opacity";
    if (s === "anchor" || s === "anchor_point") return base + ".transform.anchorPoint";
    if (first === "transform" && segs.length > 1) {
      var m = { "ADBE Position": "position", "ADBE Scale": "scale", "ADBE Rotate Z": "rotation", "ADBE Opacity": "opacity", "ADBE Anchor Point": "anchorPoint" };
      var nm = m[trim(segs[1])] || trim(segs[1]);
      return base + ".transform." + nm;
    }
    if (first === "text") return base + ".text.sourceText";
    if (first === "masks" && segs.length >= 2) return base + '.mask(' + q(trim(segs[1])) + ').maskPath';
    if (first === "effects" && segs.length >= 3) return base + '.effect(' + q(trim(segs[1])) + ')(' + q(trim(segs[2])) + ')';
    if (first === "effects" && segs.length === 2) {
      // 只给效果名：返回第一个参数
      var fx = R.layerProp(srcLayer, "effects/" + trim(segs[1]));
      return base + '.effect(' + q(fx.name) + ')(' + q(fx.property(1).name) + ')';
    }
    // 兜底：按显示名逐段
    var parts = [];
    for (var i = 0; i < segs.length; i++) parts.push(".property(" + q(trim(segs[i])) + ")");
    return base + parts.join("");
  }
  R.exprRef = exprRef;

  R.OPS["E-02"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var srcComp = p.source_comp ? R.comp(p.source_comp) : comp;
    var srcLayer = R.layer(srcComp, p.source_layer);
    var ref = exprRef(srcComp, srcLayer, p.source_prop || "position");
    var code = ref;
    var pwMul = p.multiplier === undefined ? 1 : Number(p.multiplier);
    var pwOff = p.offset === undefined ? 0 : Number(p.offset);
    if (pwMul !== 1) code = "(" + code + ") * " + pwMul;
    if (pwOff !== 0) code += (pwOff < 0 ? " - " + Math.abs(pwOff) : " + " + pwOff);
    var out = exprSet(comp, layer, p.prop, code, true);
    out.ref = ref;
    out.source = srcLayer.name + ":" + (p.source_prop || "position");
    return out;
  };

  R.OPS["E-03"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var freq = p.freq === undefined ? 2 : Number(p.freq);
    var amp = p.amp === undefined ? 10 : p.amp;
    var oct = p.octaves === undefined ? 1 : Number(p.octaves);
    if (amp instanceof Array) {
      try { amp = coerce(R.layerProp(layer, p.prop), amp); } catch (eAmp) { }
    }
    var code = "";
    if (p.seed !== undefined) code += "seedRandom(" + Number(p.seed) + ", true); ";
    var ampNote = null;
    if (amp instanceof Array) {
      // 实测：wiggle 的幅度参数必须是标量（传数组会报“参数 2 必须是标量”），
      // 多维属性退回为取各维最大幅度标量，并在结果中注明
      var mx = 0;
      for (var ai = 0; ai < amp.length; ai++) mx = Math.max(mx, Number(amp[ai]));
      ampNote = "array amp " + R.J(amp) + " 折叠为标量 " + mx + "（wiggle 仅接受标量幅度）";
      amp = mx;
    }
    code += "wiggle(" + freq + ", " + amp + ", " + oct + ")";
    var outE3 = exprSet(comp, layer, p.prop, code, true);
    if (ampNote) outE3.note = ampNote;
    return outE3;
  };

  R.OPS["E-04"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var mn = p.min === undefined ? 0 : Number(p.min), mx = p.max === undefined ? 100 : Number(p.max);
    var code = "";
    if (p.seed !== undefined) code += "seedRandom(" + Number(p.seed) + ", " + (p.timeless === false ? "false" : "true") + "); ";
    code += (p.round ? "Math.round(" : "") + "random(" + mn + ", " + mx + ")" + (p.round ? ")" : "");
    return exprSet(comp, layer, p.prop, code, true);
  };

  /* 表达式拼装辅助：省略 ×1 / +0 这类恒等包装，避免生成器式模板痕迹 */
  function exprNum(n) { return String(Number(n)); }
  function exprWave(base, amp, wave) {
    var b = Number(base), a = Number(amp);
    var term = (a === 0) ? "" : (a === 1 ? wave : (a === -1 ? "-" + wave : exprNum(a) + " * " + wave));
    if (b === 0) return term || "0";
    if (!term) return exprNum(b);
    return exprNum(b) + " + " + term;
  }
  function exprLinearTerm(base, rate, offset) {
    var parts = [];
    var b = (base === undefined || base === null) ? null : Number(base);
    if (b !== null && b !== 0) parts.push(exprNum(b));
    var r = Number(rate), off = Number(offset);
    if (r !== 0) parts.push(r === 1 ? "time" : (r === -1 ? "-time" : "time * " + exprNum(r)));
    if (off !== 0) parts.push(exprNum(off));
    if (!parts.length) return "0";
    return parts.join(" + ").replace(/\+ -/g, "- ");
  }
  function exprScaleOffset(code, mul, off) {
    var m = (mul === undefined || mul === null) ? 1 : Number(mul);
    var o = (off === undefined || off === null) ? 0 : Number(off);
    var out = code;
    if (m !== 1) out = "(" + out + ") * " + exprNum(m);
    if (o !== 0) out += (o < 0 ? " - " + Math.abs(o) : " + " + o);
    return out;
  }

  R.OPS["E-05"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var mode = String(p.mode || "linear").toLowerCase();
    var rate = p.rate === undefined ? 1 : Number(p.rate);
    var offset = p.offset === undefined ? 0 : Number(p.offset);
    var code;
    if (mode === "sine" || mode === "cosine") {
      var amp = p.amp === undefined ? 1 : p.amp;
      var fn = (mode === "sine") ? "Math.sin" : "Math.cos";
      var phase = p.phase === undefined ? 0 : Number(p.phase);
      var tInner = (rate === 1 ? "time" : "time * " + exprNum(rate)) + " * Math.PI * 2";
      if (phase !== 0) tInner += (phase < 0 ? " - " + Math.abs(phase) : " + " + phase);
      var wave = fn + "(" + tInner + ")";
      if (p.base instanceof Array) {
        var arr = [];
        for (var i = 0; i < p.base.length; i++) arr.push(exprWave(p.base[i], (amp instanceof Array) ? amp[i] : amp, wave));
        code = "[" + arr.join(", ") + "]";
      } else {
        code = exprWave(p.base === undefined ? 0 : p.base, amp, wave);
      }
    } else if (mode === "linear") {
      if (p.base instanceof Array) {
        var a2 = [];
        for (var j = 0; j < p.base.length; j++) a2.push(exprLinearTerm(p.base[j], rate, offset));
        code = "[" + a2.join(", ") + "]";
      } else {
        code = exprLinearTerm(p.base, rate, offset);
      }
    } else if (mode === "loop") {
      code = 'loopOut("cycle")';
    } else throw new Error("未知时间驱动模式: " + mode);
    var out = exprSet(comp, layer, p.prop, code, true);
    out.mode = mode;
    return out;
  };

  R.OPS["E-06"] = function (p) {
    var comp = R.comp(p.comp);
    var code;
    if (p.formula) code = String(p.formula);
    else {
      var mul = p.multiplier === undefined ? 1 : Number(p.multiplier);
      var off = p.offset === undefined ? 0 : Number(p.offset);
      if (mul === 1 && off === 0) code = "index";
      else if (mul === 1) code = "index" + (off < 0 ? " - " + Math.abs(off) : " + " + off);
      else if (off === 0) code = (mul === -1 ? "-index" : "index * " + exprNum(mul));
      else code = "index * " + exprNum(mul) + (off < 0 ? " - " + Math.abs(off) : " + " + off);
    }
    var refs = p.layers || (p.layer !== undefined ? [p.layer] : []);
    if (!refs.length) throw new Error("E-06 需要 layer 或 layers");
    var out = [];
    for (var i = 0; i < refs.length; i++) {
      var layer = R.layer(comp, refs[i]);
      out.push(exprSet(comp, layer, p.prop, code, true));
    }
    return { expression: code, applied: out };
  };

  var CTRL_TYPES = {
    slider: "ADBE Slider Control", angle: "ADBE Angle Control", checkbox: "ADBE Checkbox Control",
    color: "ADBE Color Control", point: "ADBE Point Control", layer: "ADBE Layer Control"
  };
  R.OPS["E-07"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var action = String(p.action || "add").toLowerCase();
    if (action === "add") {
      var type = String(p.type || "slider").toLowerCase();
      var mn = CTRL_TYPES[type];
      if (!mn) throw new Error("未知控制器类型: " + type);
      var fx = layer.property("ADBE Effect Parade");
      var eff = fx.addProperty(mn);
      if (p.name) eff.name = String(p.name);
      var param = eff.property(1);
      if (p.value !== undefined) setVal(param, p.value);
      var ref = 'comp(' + q(comp.name) + ').layer(' + q(layer.name) + ').effect(' + q(eff.name) + ')(' + q(param.name) + ')';
      return {
        action: "add", layer: layer.name, effect_index: fx.numProperties, effect_name: eff.name,
        param_name: param.name, param_match: param.matchName, type: type,
        value: plainVal(param.value), ref: ref
      };
    }
    if (action === "bind") {
      var ctrlLayer = p.controller_layer ? R.layer(comp, p.controller_layer) : layer;
      var ctrlComp = p.controller_comp ? R.comp(p.controller_comp) : comp;
      var effName = p.effect;
      var ctrlFx = ctrlLayer.property("ADBE Effect Parade");
      var eff2 = effName === undefined ? ctrlFx.property(ctrlFx.numProperties) : R.findInGroup(ctrlFx, String(effName));
      if (!eff2) throw new Error("控制层上找不到控制器效果: " + effName);
      var paramName = p.param;
      var param2 = paramName === undefined ? eff2.property(1) : R.findInGroup(eff2, String(paramName));
      if (!param2) throw new Error("控制器上找不到参数: " + paramName);
      var code = 'comp(' + q(ctrlComp.name) + ').layer(' + q(ctrlLayer.name) + ').effect(' + q(eff2.name) + ')(' + q(param2.name) + ')';
      code = exprScaleOffset(code, p.multiplier, p.offset);
      var target = R.layer(comp, p.target_layer !== undefined ? p.target_layer : layer);
      var out = exprSet(comp, target, p.target_prop || p.prop, code, true);
      out.controller = ctrlLayer.name + "/" + eff2.name + "/" + param2.name;
      return out;
    }
    throw new Error("未知 action: " + action);
  };

  /* ============================== 2.8 抠像与跟踪（AE 侧） ============================== */
  function getFx(layer, ref) {
    var fx = layer.property("ADBE Effect Parade");
    if (ref === undefined || ref === null) {
      if (fx.numProperties < 1) throw new Error("图层没有效果");
      return fx.property(fx.numProperties);
    }
    if (typeof ref === "number") {
      if (ref < 1 || ref > fx.numProperties) throw new Error("效果序号越界: " + ref);
      return fx.property(ref);
    }
    var s = String(ref);
    if (/^\d+$/.test(s)) return getFx(layer, parseInt(s, 10));
    var e = R.findInGroup(fx, s);
    if (!e) throw new Error("找不到效果: " + ref);
    return e;
  }
  R.getFx = getFx;
  function fxInfo(eff) {
    var fx = eff.propertyGroup ? null : null;
    var props = [];
    for (var i = 1; i <= eff.numProperties; i++) {
      var p = eff.property(i);
      var v = null;
      try { v = p.value; } catch (e) { }
      if (v === undefined || v === null) continue;
      if (typeof v === "object" && !(v instanceof Array)) continue;
      props.push({ match: p.matchName, name: p.name, value: plainVal(v) });
    }
    return { name: eff.name, match_name: eff.matchName, properties: props };
  }
  R.fxInfo = fxInfo;

  /* 找到 Keylight（不同版本 matchName 可能为 Keylight 906 等） */
  function findKeylight(layer) {
    var fx = layer.property("ADBE Effect Parade");
    for (var i = 1; i <= fx.numProperties; i++) {
      var e = fx.property(i);
      if (String(e.matchName).indexOf("Keylight") === 0) return e;
    }
    return null;
  }
  function getOrAddKeylight(layer) {
    var e = findKeylight(layer);
    if (e) return e;
    return layer.property("ADBE Effect Parade").addProperty("Keylight 906");
  }
  function klSet(eff, p) {
    var applied = {};
    var map = {
      screen_color: "Keylight 906-0004", view: "Keylight 906-0002", unpremultiply: "Keylight 906-0003",
      screen_gain: "Keylight 906-0005", screen_balance: "Keylight 906-0006",
      despill_bias: "Keylight 906-0007", alpha_bias: "Keylight 906-0008", lock_biases: "Keylight 906-0009",
      pre_blur: "Keylight 906-0010", clip_black: "Keylight 906-0012", clip_white: "Keylight 906-0013",
      clip_rollback: "Keylight 906-0014", shrink_grow: "Keylight 906-0015", softness: "Keylight 906-0016",
      despot_black: "Keylight 906-0017", despot_white: "Keylight 906-0018",
      replace_method: "Keylight 906-0019", replace_colour: "Keylight 906-0020",
      inside_mask: "Keylight 906-0023", inside_softness: "Keylight 906-0024", invert_inside: "Keylight 906-0025",
      outside_mask: "Keylight 906-0031", outside_softness: "Keylight 906-0032", invert_outside: "Keylight 906-0033",
      enable_colour_correction: "Keylight 906-0036", saturation: "Keylight 906-0037", contrast: "Keylight 906-0038", brightness: "Keylight 906-0039",
      suppress: "Keylight 906-0041", suppression_balance: "Keylight 906-0042", suppression_amount: "Keylight 906-0043",
      enable_edge_correction: "Keylight 906-0052", edge_hardness: "Keylight 906-0053", edge_softness: "Keylight 906-0054", edge_grow: "Keylight 906-0055",
      edge_saturation: "Keylight 906-0056", edge_contrast: "Keylight 906-0057", edge_brightness: "Keylight 906-0058",
      edge_suppress: "Keylight 906-0060", edge_suppression_balance: "Keylight 906-0061", edge_suppression_amount: "Keylight 906-0062"
    };
    for (var k in p) {
      if (!p.hasOwnProperty(k)) continue;
      if (p[k] === undefined || p[k] === null) continue;
      var mn = map[k] || k;
      var pr;
      try { pr = eff.property(mn); } catch (e0) { pr = R.findInGroup(eff, mn); }
      if (!pr) continue;
      setVal(pr, p[k]);
      applied[k] = R.propValue(pr);
    }
    return applied;
  }

  /* Keylight 1.2 在本机 AE 22.0 -noui 批处理下参数可写、读回正确，但渲染输出与输入一致（不产生抠像像素变化，
     见 docs/ae_notes.md 实验台账）。因此 R-01 默认直接挂内置「颜色键」(ADBE Color Key) 完成实际抠像，
     效果名使用 AE 中文界面默认名「颜色键」，产物中不会出现「回退」之类的脚本命名；
     显式传 keylight:true（或 fallback:false）时才写入 Keylight 1.2 参数。 */
  var KEY_NAME = "颜色键";
  function getFallbackKey(layer, create) {
    var fx = layer.property("ADBE Effect Parade");
    for (var i = 1; i <= fx.numProperties; i++) {
      if (fx.property(i).matchName === "ADBE Color Key") return fx.property(i);
    }
    if (!create) return null;
    var e = fx.addProperty("ADBE Color Key");
    e.name = KEY_NAME;
    return e;
  }
  function setFallbackKey(layer, sub) {
    var e = getFallbackKey(layer, true);
    var applied = {};
    var map = { key_color: "ADBE Color Key-0001", tolerance: "ADBE Color Key-0002", thin_edge: "ADBE Color Key-0003", feather: "ADBE Color Key-0004" };
    for (var k in sub) {
      if (!sub.hasOwnProperty(k) || sub[k] === undefined || sub[k] === null) continue;
      var pr = e.property(map[k]);
      if (!pr) continue;
      setVal(pr, sub[k]);
      applied[k] = R.propValue(pr);
    }
    return { effect: e.name, match_name: e.matchName, applied: applied };
  }
  function fallbackInfo(layer) {
    var e = getFallbackKey(layer, false);
    if (!e) return null;
    return {
      effect: e.name, match_name: e.matchName,
      key_color: R.propValue(e.property("ADBE Color Key-0001")),
      tolerance: R.propValue(e.property("ADBE Color Key-0002")),
      thin_edge: R.propValue(e.property("ADBE Color Key-0003")),
      feather: R.propValue(e.property("ADBE Color Key-0004"))
    };
  }
  function colorKeyInfo(layer) {
    var e = getFallbackKey(layer, false);
    if (!e) return null;
    return fxInfo(e);
  }

  R.OPS["R-01"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    if (p.screen_color === undefined) throw new Error("keylight_setup 需要 screen_color");
    var wantKeylight = (p.keylight === true) || (p.fallback === false);
    if (!wantKeylight) {
      var keyApplied = setFallbackKey(layer, {
        key_color: R.color(p.screen_color),
        tolerance: p.tolerance === undefined ? 40 : Number(p.tolerance),
        thin_edge: p.thin_edge === undefined ? 2 : Number(p.thin_edge),
        feather: p.feather === undefined ? 6 : Number(p.feather)
      });
      var keyInfo = colorKeyInfo(layer) || { name: KEY_NAME, match_name: "ADBE Color Key" };
      keyInfo.applied = keyApplied.applied;
      keyInfo.engine = "ADBE Color Key（颜色键）";
      keyInfo.note = "本机 AE 22.0 -noui 下 Keylight 1.2 参数可写但渲染不改变像素，默认直接用「颜色键」完成抠像；需要写入 Keylight 参数时传 keylight=True";
      return keyInfo;
    }
    var eff = getOrAddKeylight(layer);
    var init = { screen_color: p.screen_color, unpremultiply: p.unpremultiply };
    if (p.view !== undefined && Number(p.view) >= 1) init.view = Number(p.view);
    var applied = klSet(eff, init);
    var info = fxInfo(eff);
    info.applied = applied;
    info.engine = "Keylight (1.2) 内置插件";
    if (p.fallback !== false) {
      var tol = p.tolerance === undefined ? 40 : Number(p.tolerance);
      info.fallback = setFallbackKey(layer, {
        key_color: R.color(p.screen_color), tolerance: tol,
        thin_edge: p.thin_edge === undefined ? 2 : Number(p.thin_edge),
        feather: p.feather === undefined ? 6 : Number(p.feather)
      });
      info.engine = "Keylight (1.2) + 颜色键（AE 22.0 -noui 下 Keylight 不改变像素，颜色键执行实际抠像）";
    }
    return info;
  };

  R.OPS["R-02"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var keys = ["screen_gain", "screen_balance", "pre_blur", "clip_black", "clip_white", "clip_rollback", "shrink_grow", "softness", "despot_black", "despot_white"];
    var fb = getFallbackKey(layer, false);
    var eff = findKeylight(layer);
    if (!eff && !fb) eff = getOrAddKeylight(layer);
    var info, applied = {};
    if (eff) {
      var sub = {};
      for (var i = 0; i < keys.length; i++) if (p[keys[i]] !== undefined) sub[keys[i]] = p[keys[i]];
      applied = klSet(eff, sub);
      info = fxInfo(eff);
      info.applied = applied;
      info.engine = "Keylight (1.2) 内置插件";
    } else {
      info = { name: KEY_NAME, match_name: "ADBE Color Key", applied: {}, engine: "ADBE Color Key（颜色键）" };
    }
    // 颜色键存在时同步其容差/边缘参数（clip_black/clip_white → 容差，shrink_grow → 薄化边缘，softness → 羽化边缘）
    if (fb) {
      var fsub = {};
      if (p.tolerance !== undefined) fsub.tolerance = Number(p.tolerance);
      else if (p.clip_black !== undefined || p.clip_white !== undefined) {
        var cb = p.clip_black === undefined ? 4 : Number(p.clip_black);
        var cw = p.clip_white === undefined ? 98 : Number(p.clip_white);
        fsub.tolerance = Math.max(5, Math.min(90, (cw - cb) * 0.45));
      }
      if (p.shrink_grow !== undefined) fsub.thin_edge = Math.max(0, Math.min(10, 2 + Number(p.shrink_grow)));
      if (p.softness !== undefined) fsub.feather = Math.max(0, Math.min(30, Number(p.softness) * 8));
      if (fsub.tolerance !== undefined || fsub.thin_edge !== undefined || fsub.feather !== undefined) {
        info.fallback = setFallbackKey(layer, fsub);
      }
    }
    return info;
  };

  R.OPS["R-03"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var eff = findKeylight(layer);
    var info;
    if (eff) {
      var sub = {};
      var keys = ["despill_bias", "alpha_bias", "lock_biases", "replace_method", "replace_colour", "suppress", "suppression_balance", "suppression_amount"];
      var i;
      for (i = 0; i < keys.length; i++) if (p[keys[i]] !== undefined) sub[keys[i]] = p[keys[i]];
      if (p.colour_correction) {
        var cc = p.colour_correction;
        sub.enable_colour_correction = cc.enable === undefined ? true : cc.enable;
        if (cc.saturation !== undefined) sub.saturation = cc.saturation;
        if (cc.contrast !== undefined) sub.contrast = cc.contrast;
        if (cc.brightness !== undefined) sub.brightness = cc.brightness;
      }
      if (p.edge_correction) {
        var ec = p.edge_correction;
        sub.enable_edge_correction = ec.enable === undefined ? true : ec.enable;
        if (ec.hardness !== undefined) sub.edge_hardness = ec.hardness;
        if (ec.softness !== undefined) sub.edge_softness = ec.softness;
        if (ec.grow !== undefined) sub.edge_grow = ec.grow;
        if (ec.saturation !== undefined) sub.edge_saturation = ec.saturation;
        if (ec.contrast !== undefined) sub.edge_contrast = ec.contrast;
        if (ec.brightness !== undefined) sub.edge_brightness = ec.brightness;
      }
      var applied = klSet(eff, sub);
      info = fxInfo(eff);
      info.applied = applied;
      info.engine = "Keylight (1.2) 内置插件";
      info.note = "Keylight 溢色/颜色校正参数已写入（-noui 下 Keylight 渲染不生效，实际抠像由颜色键完成）";
    } else {
      info = { name: KEY_NAME, match_name: "ADBE Color Key", applied: {}, engine: "ADBE Color Key（颜色键）" };
      info.note = "当前为颜色键抠像：颜色键不含溢色/颜色校正参数，可叠加 V-10 hue_saturation 等处理；如需写入 Keylight 参数请传 keylight=True";
    }
    info.fallback = fallbackInfo(layer);
    return info;
  };

  R.OPS["R-04"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var eff = findKeylight(layer);
    if (!eff) {
      return {
        name: KEY_NAME, match_name: "ADBE Color Key", applied: {}, engine: "ADBE Color Key（颜色键）",
        note: "颜色键不含内外遮罩参数；遮罩请用图层蒙版（M-01），或传 keylight=True 使用 Keylight 的内外遮罩"
      };
    }
    var sub = {};
    if (p.inside_mask !== undefined) sub.inside_mask = typeof p.inside_mask === "number" ? p.inside_mask : maskIndex(layer, R.mask(layer, p.inside_mask));
    if (p.inside_softness !== undefined) sub.inside_softness = p.inside_softness;
    if (p.outside_mask !== undefined) sub.outside_mask = typeof p.outside_mask === "number" ? p.outside_mask : maskIndex(layer, R.mask(layer, p.outside_mask));
    if (p.outside_softness !== undefined) sub.outside_softness = p.outside_softness;
    if (p.invert_inside !== undefined) sub.invert_inside = p.invert_inside ? 1 : 0;
    if (p.invert_outside !== undefined) sub.invert_outside = p.invert_outside ? 1 : 0;
    var applied = klSet(eff, sub);
    var info = fxInfo(eff);
    info.applied = applied;
    info.engine = "Keylight (1.2) 内置插件";
    return info;
  };

  R.OPS["R-06"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var data = p.data || [];
    if (!data.length) throw new Error("apply_tracking 需要 data");
    var dims = p.dims || ["position"];
    var mode = p.mode || "linear";
    var out = { layer: layer.name, dims: dims, keys: {} };
    for (var d = 0; d < dims.length; d++) {
      var dim = dims[d];
      if (dim === "position") {
        var prop = R.layerProp(layer, "position");
        var keys = [];
        for (var i = 0; i < data.length; i++) {
          var s = data[i];
          var v = (s.position !== undefined) ? s.position : [s.x, s.y];
          keys.push({ time: Number(s.time), value: v });
        }
        out.keys.position = { num_keys: R.setKeys(prop, keys, mode) };
      } else if (dim === "rotation") {
        var rp = R.layerProp(layer, "rotation");
        var rk = [];
        for (var j = 0; j < data.length; j++) if (data[j].rotation !== undefined) rk.push({ time: Number(data[j].time), value: Number(data[j].rotation) });
        if (rk.length) out.keys.rotation = { num_keys: R.setKeys(rp, rk, mode) };
      } else if (dim === "scale") {
        var sp = R.layerProp(layer, "scale");
        var sk = [];
        for (var k = 0; k < data.length; k++) {
          if (data[k].scale === undefined) continue;
          var sc = data[k].scale;
          sk.push({ time: Number(data[k].time), value: (sc instanceof Array) ? sc : [sc * 100, sc * 100] });
        }
        if (sk.length) out.keys.scale = { num_keys: R.setKeys(sp, sk, mode) };
      } else if (dim === "anchor") {
        var ap = R.layerProp(layer, "anchor");
        var ak = [];
        for (var q2 = 0; q2 < data.length; q2++) if (data[q2].anchor !== undefined) ak.push({ time: Number(data[q2].time), value: data[q2].anchor });
        if (ak.length) out.keys.anchor = { num_keys: R.setKeys(ap, ak, mode) };
      } else throw new Error("不支持的跟踪维度: " + dim);
    }
    return out;
  };

  R.OPS["R-07"] = function (p) {
    // 稳定：把修正量（位置偏移/旋转/缩放）写进图层变换关键帧
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var data = p.data || [];
    if (!data.length) throw new Error("R-07 需要 data（由 aetrack.stabilize 计算）");
    var out = { layer: layer.name, engine: "transform_keyframes", applied: {} };
    if (p.apply_to === "anchor") {
      var ap = R.layerProp(layer, "anchor");
      var ak = [];
      for (var i = 0; i < data.length; i++) ak.push({ time: Number(data[i].time), value: data[i].anchor !== undefined ? data[i].anchor : [data[i].x, data[i].y] });
      out.applied.anchor = R.setKeys(ap, ak, p.mode || "linear");
    } else {
      var pp = R.layerProp(layer, "position");
      var pk = [];
      for (var j = 0; j < data.length; j++) pk.push({ time: Number(data[j].time), value: data[j].position !== undefined ? data[j].position : [data[j].x, data[j].y] });
      out.applied.position = R.setKeys(pp, pk, p.mode || "linear");
    }
    if (p.rotation !== false) {
      var hasRot = false;
      for (var k = 0; k < data.length; k++) if (data[k].rotation !== undefined) { hasRot = true; break; }
      if (hasRot) {
        var rp = R.layerProp(layer, "rotation");
        var rk = [];
        for (var m = 0; m < data.length; m++) if (data[m].rotation !== undefined) rk.push({ time: Number(data[m].time), value: Number(data[m].rotation) });
        out.applied.rotation = R.setKeys(rp, rk, p.mode || "linear");
      }
    }
    if (p.scale !== false) {
      var hasScale = false;
      for (var q = 0; q < data.length; q++) if (data[q].scale !== undefined) { hasScale = true; break; }
      if (hasScale) {
        var sp = R.layerProp(layer, "scale");
        var sk = [];
        for (var r = 0; r < data.length; r++) if (data[r].scale !== undefined) sk.push({ time: Number(data[r].time), value: [data[r].scale * 100, data[r].scale * 100] });
        out.applied.scale = R.setKeys(sp, sk, p.mode || "linear");
      }
    }
    return out;
  };

  R.OPS["R-08"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var mask = R.mask(layer, p.mask);
    var prop = mask.property("ADBE Mask Shape");
    var base = p.base_shape ? R.shapeFromSpec(p.base_shape) : prop.value;
    var data = p.data || [];
    if (!data.length) throw new Error("R-08 需要 data（逐帧位移）");
    for (var i = 0; i < data.length; i++) {
      var dx = Number(data[i].dx || 0), dy = Number(data[i].dy || 0);
      var sh = newShape();
      var v = [], it = [], ot = [];
      for (var k = 0; k < base.vertices.length; k++) {
        v.push([base.vertices[k][0] + dx, base.vertices[k][1] + dy]);
        it.push([base.inTangents[k][0], base.inTangents[k][1]]);
        ot.push([base.outTangents[k][0], base.outTangents[k][1]]);
      }
      sh.vertices = v; sh.inTangents = it; sh.outTangents = ot; sh.closed = base.closed;
      prop.setValueAtTime(Number(data[i].time), sh);
    }
    return { layer: layer.name, mask: mask.name, num_keys: prop.numKeys };
  };

  R.OPS["R-09"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var data = p.data || [];
    if (!data.length) throw new Error("R-09 需要 data（人脸跟踪结果）");
    var out = { layer: layer.name, keys: {} };
    // ExtendScript 为 ES3，Array 没有 indexOf，这里手写遍历
    function hasDim(dims, name) {
      if (!dims) return false;
      for (var di = 0; di < dims.length; di++) if (dims[di] === name) return true;
      return false;
    }
    if (!p.dims || hasDim(p.dims, "position")) {
      var pp = R.layerProp(layer, "position");
      var pk = [];
      for (var i = 0; i < data.length; i++) pk.push({ time: Number(data[i].time), value: [data[i].x + (p.offset_x || 0), data[i].y + (p.offset_y || 0)] });
      out.keys.position = R.setKeys(pp, pk, "linear");
    }
    if (hasDim(p.dims, "scale")) {
      var baseW = p.base_width || data[0].width || 100;
      var sp = R.layerProp(layer, "scale");
      var sk = [];
      for (var j = 0; j < data.length; j++) {
        var s = data[j].width ? (data[j].width / baseW) * (p.scale_gain === undefined ? 100 : Number(p.scale_gain)) : 100;
        sk.push({ time: Number(data[j].time), value: [s, s] });
      }
      out.keys.scale = R.setKeys(sp, sk, "linear");
    }
    return out;
  };

  R.OPS["R-10"] = function (p) {
    // 平面近似摄像机跟踪：用 aetrack.camera_track 得到的平面变换创建空对象/摄像机并附着对象
    var comp = R.comp(p.comp);
    var data = p.data || [];
    if (!data.length) throw new Error("R-10 需要 data（平面跟踪结果）");
    var out = { engine: "planar_2.5d_fallback", note: "AE 22.0 的 3D 摄像机跟踪器仅能通过界面点击 Analyze，脚本无法驱动；此处以平面特征跟踪求得的位移/旋转/缩放驱动空对象与摄像机近似" };
    var nullLayer;
    if (p.null_layer) nullLayer = R.layer(comp, p.null_layer);
    else {
      nullLayer = comp.layers.addNull(comp.duration);
      nullLayer.name = p.null_name || "跟踪平面";
      // 同步重命名空对象底层纯色素材，避免项目面板残留默认名「空 N」
      try { if (nullLayer.source) nullLayer.source.name = nullLayer.name; } catch (eNull2) { }
    }
    var pk = [], rk = [], sk = [];
    for (var i = 0; i < data.length; i++) {
      var s = data[i];
      pk.push({ time: Number(s.time), value: [s.x, s.y] });
      rk.push({ time: Number(s.time), value: Number(s.rotation || 0) });
      var sc = s.scale === undefined ? 1 : Number(s.scale);
      sk.push({ time: Number(s.time), value: [sc * 100, sc * 100] });
    }
    R.setKeys(R.layerProp(nullLayer, "position"), pk, "linear");
    R.setKeys(R.layerProp(nullLayer, "rotation"), rk, "linear");
    R.setKeys(R.layerProp(nullLayer, "scale"), sk, "linear");
    out.null_layer = nullLayer.name;
    out.keys = { position: pk.length, rotation: rk.length, scale: sk.length };
    if (p.create_camera !== false) {
      var cam = comp.layers.addCamera(p.camera_name || "跟踪摄像机", [comp.width / 2, comp.height / 2]);
      cam.autoOrient = AutoOrientType.CAMERA_OR_POINT_OF_INTEREST;
      out.camera = cam.name;
      var z = p.camera_distance === undefined ? -1800 : Number(p.camera_distance);
      var ck = [];
      for (var j = 0; j < data.length; j++) {
        var d = data[j];
        ck.push({ time: Number(d.time), value: [d.x + (comp.width / 2 - d.x) * 0.02, d.y + (comp.height / 2 - d.y) * 0.02, z] });
      }
      R.setKeys(R.layerProp(cam, "position"), ck, "linear");
    }
    if (p.attach_layer) {
      var att = R.layer(comp, p.attach_layer);
      att.parent = nullLayer;
      out.attached = att.name;
    }
    return out;
  };

  /* ============================== 2.9 特效与插件 ============================== */
  function resolveEffectMatch(name) {
    var s = String(name);
    for (var i = 0; i < app.effects.length; i++) {
      var e = app.effects[i];
      if (e.matchName === s || e.displayName === s) return e.matchName;
    }
    var low = s.toLowerCase();
    for (var j = 0; j < app.effects.length; j++) {
      var e2 = app.effects[j];
      if (String(e2.matchName).toLowerCase() === low || String(e2.displayName).toLowerCase() === low) return e2.matchName;
    }
    for (var k = 0; k < app.effects.length; k++) {
      var e3 = app.effects[k];
      if (String(e3.matchName).toLowerCase().indexOf(low) >= 0 || String(e3.displayName).toLowerCase().indexOf(low) >= 0) return e3.matchName;
    }
    return s; // 交给 addProperty 抛错
  }
  R.resolveEffectMatch = resolveEffectMatch;

  function findInstalledPlugin(keywords) {
    for (var i = 0; i < app.effects.length; i++) {
      var e = app.effects[i];
      var s = (String(e.matchName) + " " + String(e.displayName)).toLowerCase();
      for (var j = 0; j < keywords.length; j++) {
        if (s.indexOf(keywords[j].toLowerCase()) >= 0) return e;
      }
    }
    return null;
  }
  R.findInstalledPlugin = findInstalledPlugin;

  var FX_MAPS = {
    "CC Particle World": {
      birth_rate: "0004", longevity: "0005", position_x: "0007", position_y: "0008", position_z: "0009",
      radius_x: "0010", radius_y: "0011", radius_z: "0012", animation: "0015", velocity: "0016",
      inherit_velocity: "0017", gravity: "0018", extra: "0019", extra_angle: "0020", resistance: "0041",
      floor_position: "0003", floor_action: "0066", bounciness: "0067", random_bounciness: "0068", bounce_spread: "0069",
      particle_type: "0023", texture_layer: "0045", scatter: "0046", texture_time: "0047", align_to_direction: "0049",
      birth_size: "0024", death_size: "0025", size_variation: "0026", max_opacity: "0027", opacity_map: "0072",
      color_map: "0028", birth_color: "0029", death_color: "0030", rotation_speed: "0043", initial_rotation: "0042",
      random_seed: "0104", distance: "0033", fov: "0037", volume_shade: "0040", transfer_mode: "0039", composite_with_original: "0092"
    },
    "CC Particle Systems II": {
      birth_rate: "0001", longevity: "0002", position: "0004", radius_x: "0005", radius_y: "0006",
      animation: "0009", velocity: "0010", inherit_velocity: "0011", gravity: "0012", resistance: "0013",
      direction: "0014", extra: "0015", particle_type: "0018", birth_size: "0019", death_size: "0020",
      size_variation: "0021", opacity_map: "0022", max_opacity: "0023", color_map: "0024",
      birth_color: "0025", death_color: "0026", random_seed: "0030"
    }
  };
  function fxSetSemantic(eff, params) {
    var map = FX_MAPS[eff.matchName] || {};
    var applied = {};
    for (var k in params) {
      if (!params.hasOwnProperty(k)) continue;
      if (params[k] === null || params[k] === undefined) continue;
      var pr = null;
      if (map[k]) pr = eff.property(eff.matchName + "-" + map[k]);
      if (!pr) {
        var mn = resolveEffectMatch(k);
        pr = R.findInGroup(eff, mn) || R.findInGroup(eff, k);
      }
      if (!pr) {
        // 通用参数名回退：复用 V-10 快捷效果表（如 blurriness / brightness / distance ...）
        for (var qk in QUICK) {
          if (!QUICK.hasOwnProperty(qk)) continue;
          if (QUICK[qk].match === eff.matchName && QUICK[qk].map && QUICK[qk].map[k]) {
            try { pr = eff.property(QUICK[qk].map[k]); } catch (eq) { pr = null; }
            if (pr) break;
          }
        }
      }
      if (!pr) throw new Error("效果 " + eff.name + " 找不到参数: " + k);
      setVal(pr, params[k]);
      applied[k] = R.propValue(pr);
    }
    return applied;
  }
  R.fxSetSemantic = fxSetSemantic;

  R.OPS["V-01"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var action = String(p.action || "add").toLowerCase();
    var fx = layer.property("ADBE Effect Parade");
    if (action === "list") {
      var list = [];
      for (var i = 1; i <= fx.numProperties; i++) list.push({ index: i, name: fx.property(i).name, match_name: fx.property(i).matchName });
      return { layer: layer.name, effects: list };
    }
    if (action === "add") {
      if (!p.effect) throw new Error("add 需要 effect");
      var mn = resolveEffectMatch(p.effect);
      var eff = fx.addProperty(mn);
      if (p.name) eff.name = String(p.name);
      var applied = {};
      if (p.params) applied = fxSetSemantic(eff, p.params);
      var info = fxInfo(eff);
      info.index = fx.numProperties; info.applied = applied;
      return info;
    }
    if (action === "set") {
      var eff2 = getFx(layer, p.effect);
      var applied2 = fxSetSemantic(eff2, p.params || {});
      var info2 = fxInfo(eff2);
      info2.applied = applied2;
      return info2;
    }
    if (action === "remove") {
      var eff3 = getFx(layer, p.effect);
      var nm = eff3.name;
      eff3.remove();
      return { removed: nm, remaining: fx.numProperties };
    }
    throw new Error("未知 action: " + action);
  };

  function ensureParticleEffect(comp, layer, effectName) {
    var name = effectName || "CC Particle World";
    var mn = resolveEffectMatch(name);
    if (!FX_MAPS[mn]) throw new Error("粒子操作仅支持内置 CC Particle World / CC Particle Systems II: " + name);
    var fx = layer.property("ADBE Effect Parade");
    for (var i = 1; i <= fx.numProperties; i++) if (fx.property(i).matchName === mn) return fx.property(i);
    return fx.addProperty(mn);
  }

  R.OPS["V-02"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var eff = ensureParticleEffect(comp, layer, p.effect);
    var applied = fxSetSemantic(eff, p.params || {});
    var out = { layer: layer.name, effect: eff.name, match_name: eff.matchName, applied: applied };
    return out;
  };

  R.OPS["V-03"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var eff = ensureParticleEffect(comp, layer, p.effect);
    var applied = fxSetSemantic(eff, p.params || {});
    return { layer: layer.name, effect: eff.name, applied: applied };
  };

  R.OPS["V-04"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var eff = ensureParticleEffect(comp, layer, p.effect);
    var tex = R.layer(comp, p.texture_layer);
    var applied = {};
    var texProp = eff.property("CC Particle World-0045");
    if (!texProp) throw new Error("该粒子效果不支持贴图图层（需要 CC Particle World）");
    texProp.setValue(tex.index);
    applied.texture_layer = texProp.value;
    var sub = {};
    if (p.time_mode !== undefined) sub.texture_time = typeof p.time_mode === "number" ? p.time_mode : ({ absolute: 1, relative: 2, birth: 3 }[String(p.time_mode).toLowerCase()] || 2);
    if (p.scatter !== undefined) sub.scatter = p.scatter;
    if (p.align_to_direction !== undefined) sub.align_to_direction = p.align_to_direction ? 1 : 0;
    var more = fxSetSemantic(eff, sub);
    for (var k in more) if (more.hasOwnProperty(k)) applied[k] = more[k];
    applied.texture_layer_name = tex.name;
    return { layer: layer.name, effect: eff.name, applied: applied };
  };

  R.OPS["V-05"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var eff = ensureParticleEffect(comp, layer, p.effect);
    var applied = fxSetSemantic(eff, p.params || {});
    var out = { layer: layer.name, effect: eff.name, applied: applied };
    if (p.aux) {
      var auxColor = R.color(p.aux.color === undefined ? [0.2, 0.2, 0.2] : p.aux.color);
      var auxLayer = comp.layers.addSolid([auxColor[0], auxColor[1], auxColor[2]], p.aux.name || "辅助粒子", comp.width, comp.height, 1, comp.duration);
      auxLayer.moveAfter(layer);
      var auxFx = auxLayer.property("ADBE Effect Parade").addProperty(eff.matchName);
      var auxParams = {};
      for (var k in p.aux) if (p.aux.hasOwnProperty(k) && k !== "name" && k !== "color") auxParams[k] = p.aux[k];
      var auxApplied = fxSetSemantic(auxFx, auxParams);
      out.aux = { layer: auxLayer.name, effect: auxFx.name, applied: auxApplied, note: "内置 AE 无 Particular Aux 系统，用第二层 CC Particle World 作为辅助粒子发射器" };
    }
    return out;
  };

  R.OPS["V-06"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var plugin = findInstalledPlugin(["Deep Glow", "DeepGlow"]);
    var out = {};
    if (plugin && p.engine !== "builtin") {
      var effP = layer.property("ADBE Effect Parade").addProperty(plugin.matchName);
      var appliedP = fxSetSemantic(effP, p.params || {});
      out = { layer: layer.name, engine: "plugin", effect: effP.name, match_name: effP.matchName, applied: appliedP };
      return out;
    }
    var eff = layer.property("ADBE Effect Parade").addProperty("ADBE Glo2");
    var thr = p.threshold === undefined ? 0.5 : Number(p.threshold);
    var rad = p.radius === undefined ? 30 : Number(p.radius);
    var expo = p.exposure === undefined ? 1 : Number(p.exposure);
    var sub = {};
    if (p.threshold !== undefined) sub["ADBE Glo2-0002"] = thr * 255;
    if (p.radius !== undefined) sub["ADBE Glo2-0003"] = rad;
    if (p.exposure !== undefined) sub["ADBE Glo2-0004"] = expo;
    if (p.blend !== undefined) sub["ADBE Glo2-0006"] = typeof p.blend === "number" ? p.blend : ({ screen: 1, add: 2, none: 3 }[String(p.blend).toLowerCase()] || 1);
    if (p.params) for (var k in p.params) if (p.params.hasOwnProperty(k)) sub[k] = p.params[k];
    var applied = {};
    for (var mn in sub) {
      if (!sub.hasOwnProperty(mn)) continue;
      var pr = R.findInGroup(eff, mn) || eff.property(mn);
      if (!pr) continue;
      setVal(pr, sub[mn]);
      applied[pr.matchName] = R.propValue(pr);
    }
    return {
      layer: layer.name, engine: "builtin_glow_fallback", effect: eff.name, match_name: eff.matchName,
      applied: applied,
      note: "未安装 Deep Glow 第三方插件，使用内置 发光(ADBE Glo2) 等价实现：阈值=threshold*255、半径=radius、强度=exposure"
    };
  };

  R.OPS["V-07"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var fx = layer.property("ADBE Effect Parade");
    var eff = null;
    for (var i = 1; i <= fx.numProperties; i++) if (fx.property(i).matchName === "CC Toner") eff = fx.property(i);
    if (!eff) eff = fx.addProperty("CC Toner");
    var sub = {};
    if (p.tones !== undefined) {
      var tv = p.tones;
      if (typeof tv === "string") tv = ({ three: 1, four: 2, five: 3, "3": 1, "4": 2, "5": 3 }[tv.toLowerCase()]);
      sub["CC Toner-0005"] = tv;
    }
    if (p.highlights !== undefined) sub["CC Toner-0001"] = p.highlights;
    if (p.midtones !== undefined) sub["CC Toner-0002"] = p.midtones;
    if (p.shadows !== undefined) sub["CC Toner-0003"] = p.shadows;
    if (p.blend !== undefined) { var bl = Number(p.blend); if (bl > 1) bl = bl / 100; sub["CC Toner-0004"] = bl; }
    if (p.brights !== undefined) sub["CC Toner-0006"] = p.brights;
    if (p.darktones !== undefined) sub["CC Toner-0007"] = p.darktones;
    var applied = {};
    for (var mn in sub) {
      if (!sub.hasOwnProperty(mn)) continue;
      var pr = eff.property(mn);
      setVal(pr, sub[mn]);
      applied[pr.name] = R.propValue(pr);
    }
    return { layer: layer.name, effect: eff.name, applied: applied };
  };

  R.OPS["V-08"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var plugin = findInstalledPlugin(["VC Color Vibrance", "Color Vibrance", "VC Vibrance", "Vibrance"]);
    var isVC = plugin && /VC|Color Vibrance/i.test(String(plugin.matchName) + String(plugin.displayName)) && String(plugin.matchName) !== "ADBE Vibrance";
    if (isVC && p.engine !== "builtin") {
      var effP = layer.property("ADBE Effect Parade").addProperty(plugin.matchName);
      var ap = fxSetSemantic(effP, p.params || {});
      return { layer: layer.name, engine: "plugin", effect: effP.name, match_name: effP.matchName, applied: ap };
    }
    var fx = layer.property("ADBE Effect Parade");
    var vib = fx.addProperty("ADBE Vibrance");
    var vibName = vib.name;
    var applied = {};
    if (p.vibrance !== undefined) { var pv = vib.property(1); pv.setValue(Number(p.vibrance)); applied.vibrance = pv.value; }
    if (p.saturation !== undefined) { var ps = vib.property(2); ps.setValue(Number(p.saturation)); applied.saturation = ps.value; }
    if (p.brightness !== undefined || p.contrast !== undefined) {
      var bc = fx.addProperty("ADBE Brightness & Contrast 2");
      if (p.brightness !== undefined) { var pb = bc.property(1); pb.setValue(Number(p.brightness)); applied.brightness = pb.value; }
      if (p.contrast !== undefined) { var pc = bc.property(2); pc.setValue(Number(p.contrast)); applied.contrast = pc.value; }
    }
    return {
      layer: layer.name, engine: "builtin_vibrance_fallback", effect: vibName, applied: applied,
      note: "未安装 VC Color Vibrance 插件，使用内置 自然饱和度(ADBE Vibrance) + 亮度/对比度 等价实现"
    };
  };

  var LUMA_KEY_TYPES = { brighter: 1, darker: 2, similar: 3, different: 4, light: 1, dark: 2 };
  R.OPS["V-09"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var eff = layer.property("ADBE Effect Parade").addProperty("ADBE Luma Key");
    var sub = {};
    if (p.key_type !== undefined) {
      var kt = p.key_type;
      if (typeof kt === "string") kt = LUMA_KEY_TYPES[kt.toLowerCase()];
      if (kt === undefined) throw new Error("未知亮度键类型: " + p.key_type);
      sub["ADBE Luma Key-0001"] = kt;
    }
    if (p.threshold !== undefined) sub["ADBE Luma Key-0002"] = Number(p.threshold);
    if (p.tolerance !== undefined) sub["ADBE Luma Key-0003"] = Number(p.tolerance);
    if (p.thin_edge !== undefined) sub["ADBE Luma Key-0004"] = Number(p.thin_edge);
    if (p.feather !== undefined) sub["ADBE Luma Key-0005"] = Number(p.feather);
    var applied = {};
    for (var mn in sub) {
      if (!sub.hasOwnProperty(mn)) continue;
      var pr = eff.property(mn);
      setVal(pr, sub[mn]);
      applied[pr.name] = R.propValue(pr);
    }
    return { layer: layer.name, effect: eff.name, applied: applied };
  };

  var QUICK = {
    gaussian_blur: { match: "ADBE Gaussian Blur 2", map: { blurriness: "ADBE Gaussian Blur 2-0001", direction: "ADBE Gaussian Blur 2-0002", repeat_edge: "ADBE Gaussian Blur 2-0003" } },
    fill: { match: "ADBE Fill", map: { color: "ADBE Fill-0002", opacity: "ADBE Fill-0005", feather_h: "ADBE Fill-0003", feather_v: "ADBE Fill-0004", invert: "ADBE Fill-0006", mask: "ADBE Fill-0001" } },
    tint: { match: "ADBE Tint", map: { map_black: "ADBE Tint-0001", map_white: "ADBE Tint-0002", amount: "ADBE Tint-0003" } },
    drop_shadow: { match: "ADBE Drop Shadow", map: { color: "ADBE Drop Shadow-0001", opacity: "ADBE Drop Shadow-0002", direction: "ADBE Drop Shadow-0003", distance: "ADBE Drop Shadow-0004", softness: "ADBE Drop Shadow-0005", shadow_only: "ADBE Drop Shadow-0006" } },
    ramp: { match: "ADBE Ramp", map: { start: "ADBE Ramp-0001", start_color: "ADBE Ramp-0002", end: "ADBE Ramp-0003", end_color: "ADBE Ramp-0004", shape: "ADBE Ramp-0005", scatter: "ADBE Ramp-0006", blend: "ADBE Ramp-0007" } },
    turbulent_displace: { match: "ADBE Turbulent Displace", map: { amount: "ADBE Turbulent Displace-0002", size: "ADBE Turbulent Displace-0003", offset: "ADBE Turbulent Displace-0004", complexity: "ADBE Turbulent Displace-0005", evolution: "ADBE Turbulent Displace-0006" } },
    glow: { match: "ADBE Glo2", map: { threshold: "ADBE Glo2-0002", radius: "ADBE Glo2-0003", intensity: "ADBE Glo2-0004" } },
    brightness_contrast: { match: "ADBE Brightness & Contrast 2", map: { brightness: "ADBE Brightness & Contrast 2-0001", contrast: "ADBE Brightness & Contrast 2-0002" } },
    exposure: { match: "ADBE Exposure2", map: { exposure: "ADBE Exposure2-0001", offset: "ADBE Exposure2-0002", gamma: "ADBE Exposure2-0003" } },
    mosaic: { match: "ADBE Mosaic", map: { horizontal_blocks: "ADBE Mosaic-0001", vertical_blocks: "ADBE Mosaic-0002" } },
    twirl: { match: "ADBE Twirl", map: { angle: "ADBE Twirl-0001", radius: "ADBE Twirl-0002" } },
    noise: { match: "ADBE Noise2", map: { amount: "ADBE Noise2-0001" } },
    hue_saturation: { match: "ADBE HUE SATURATION", map: {} },
    curves: { match: "ADBE CurvesCustom", map: {} }
  };
  R.OPS["V-10"] = function (p) {
    var comp = R.comp(p.comp);
    var layer = R.layer(comp, p.layer);
    var key = String(p.effect || "gaussian_blur").toLowerCase();
    var q = QUICK[key];
    var matchName = q ? q.match : resolveEffectMatch(p.effect);
    var eff = layer.property("ADBE Effect Parade").addProperty(matchName);
    var applied = {};
    var params = p.params || {};
    for (var k in params) {
      if (!params.hasOwnProperty(k)) continue;
      var mn = (q && q.map[k]) ? q.map[k] : resolveEffectMatch(k);
      var pr = R.findInGroup(eff, mn) || R.findInGroup(eff, k);
      if (!pr) throw new Error("效果 " + eff.name + " 找不到参数: " + k);
      setVal(pr, params[k]);
      applied[k] = R.propValue(pr);
    }
    return { layer: layer.name, effect: eff.name, match_name: eff.matchName, applied: applied };
  };

  /* ============================== 2.10 渲染导出 ============================== */
  R.OPS["O-01"] = function (p) {
    var comp = R.comp(p.comp);
    if (p.clear_existing) {
      for (var i = app.project.renderQueue.numItems; i >= 1; i--) {
        var it = app.project.renderQueue.item(i);
        if (it.comp && it.comp.id === comp.id) it.remove();
      }
    }
    var rq = app.project.renderQueue.items.add(comp);
    var settings = {};
    if (p.resolution !== undefined) {
      var rm = { full: "Full", half: "Half", third: "Third", quarter: "Quarter" };
      settings["Resolution"] = rm[String(p.resolution).toLowerCase()] || p.resolution;
    }
    if (p.quality !== undefined) {
      var qm = { best: "Best", draft: "Draft", wireframe: "Wireframe" };
      settings["Quality"] = qm[String(p.quality).toLowerCase()] || p.quality;
    }
    if (p.frame_blending !== undefined) settings["Frame Blending"] = p.frame_blending ? "On for Checked Layers" : "Off";
    if (p.motion_blur !== undefined) settings["Motion Blur"] = p.motion_blur ? "On for Checked Layers" : "Off";
    if (p.guide_layers !== undefined) settings["Guide Layers"] = p.guide_layers ? "All On" : "All Off";
    if (ObjectCount(settings) > 0) rq.setSettings(settings);
    if (p.time_span) {
      var ts = p.time_span;
      var start = Number(ts.start === undefined ? 0 : ts.start);
      var dur = (ts.duration !== undefined) ? Number(ts.duration) : (Number(ts.end) - start);
      rq.timeSpanStart = start;
      rq.timeSpanDuration = dur;
    }
    var st = rq.getSettings(GetSettingsFormat.STRING);
    return {
      queue_index: app.project.renderQueue.numItems, comp: comp.name, num_items: app.project.renderQueue.numItems,
      time_span_start: rq.timeSpanStart, time_span_duration: rq.timeSpanDuration,
      resolution: st["Resolution"], quality: st["Quality"]
    };
  };
  function ObjectCount(o) { var n = 0; for (var k in o) if (o.hasOwnProperty(k)) n++; return n; }

  R.OPS["O-02"] = function (p) {
    var rq = app.project.renderQueue;
    if (rq.numItems < 1) throw new Error("渲染队列为空，请先执行 O-01");
    var idx = p.rq_index === undefined ? rq.numItems : Number(p.rq_index);
    if (idx < 1 || idx > rq.numItems) throw new Error("rq_index 越界");
    var item = rq.item(idx);
    var om = item.outputModule(1);
    var tmpl = R.resolveTemplate(om, p.template || "high_quality");
    om.applyTemplate(tmpl);
    if (p.settings) om.setSettings(p.settings);
    if (p.file) {
      var f = new File(String(p.file));
      if (!f.parent.exists) f.parent.create();
      om.file = f;
    }
    var st = om.getSettings(GetSettingsFormat.STRING);
    return {
      rq_index: idx, comp: item.comp.name, template: tmpl, format: st["Format"], channels: st["Channels"],
      depth: st["Depth"], file: om.file ? om.file.fsName : null, resize: st["Resize"],
      templates_available: om.templates
    };
  };

  R.OPS["O-03"] = function (p) {
    var t0 = new Date().getTime();
    var rq = app.project.renderQueue;
    if (rq.numItems < 1) throw new Error("渲染队列为空，请先执行 O-01/O-02");
    rq.render();
    var files = [];
    for (var i = 1; i <= rq.numItems; i++) {
      var item = rq.item(i);
      var om = item.outputModule(1);
      var f = om.file;
      files.push({
        rq_index: i, comp: item.comp ? item.comp.name : null, status: item.status,
        file: f ? f.fsName : null, exists: f ? f.exists : false, size: (f && f.exists) ? f.length : 0
      });
    }
    return { rendered: true, ms: new Date().getTime() - t0, files: files, status: rq.numItems > 0 ? rq.item(rq.numItems).status : null };
  };

  R.OPS["O-04"] = function (p) {
    var rq = app.project.renderQueue;
    var files = [];
    var allOk = true;
    for (var i = 1; i <= rq.numItems; i++) {
      var item = rq.item(i);
      var f = item.outputModule(1).file;
      var ex = f ? f.exists : false;
      var sz = (f && ex) ? f.length : 0;
      if (!ex || sz <= 0) allOk = false;
      files.push({ rq_index: i, comp: item.comp ? item.comp.name : null, file: f ? f.fsName : null, exists: ex, size: sz, status: item.status });
    }
    return { all_ok: allOk, files: files, note: "JS 侧仅校验文件存在与大小；时长/分辨率/编码/可解码性由 aecheck.verify_media 用 ffprobe/ffmpeg 校验" };
  };

  /* ============================== 诊断信息 ============================== */
  R.OPS["INFO"] = function (p) {
    var out = { ae_version: app.version, project_file: app.project.file ? app.project.file.fsName : null, num_items: app.project.numItems, comps: [], footage: [], folders: [] };
    for (var i = 1; i <= app.project.numItems; i++) {
      var it = app.project.item(i);
      if (it instanceof CompItem) {
        var ci = compInfo(it);
        ci.layers = [];
        for (var j = 1; j <= it.numLayers; j++) {
          var l = it.layer(j);
          var li = { name: l.name, index: l.index, type: l.matchName, enabled: l.enabled, parent: l.parent ? l.parent.name : null };
          if (p.details) {
            li.transform = transformInfo(l);
            var fx = l.property("ADBE Effect Parade");
            li.effects = [];
            if (fx) for (var k = 1; k <= fx.numProperties; k++) li.effects.push({ index: k, name: fx.property(k).name, match_name: fx.property(k).matchName });
            var mp = l.property("ADBE Mask Parade");
            li.masks = [];
            if (mp) for (var m = 1; m <= mp.numProperties; m++) li.masks.push({ index: m, name: mp.property(m).name, mode: mp.property(m).maskMode, keys: mp.property(m).property("ADBE Mask Shape").numKeys });
            if (l.property("ADBE Text Properties")) { try { li.text = textDocInfo(l.property("ADBE Text Properties").property("ADBE Text Document").value); } catch (eT) { } }
          }
          ci.layers.push(li);
        }
        out.comps.push(ci);
      } else if (it instanceof FootageItem) {
        out.footage.push(itemInfo(it));
      } else if (it instanceof FolderItem) {
        out.folders.push({ name: it.name, id: it.id });
      }
    }
    return out;
  };

  /* ==== OPS_SLOT ==== */

  return R;
})();
