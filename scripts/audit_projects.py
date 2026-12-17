"""scripts/audit_projects.py —— 产物成分与自动化痕迹审计

用本机 AE 重新打开 out/flows/*.aep 与 out/smoke/smoke.aep，深度导出：
项目项（素材/文件夹/合成）、每层类型/开关/父子/轨道遮罩、变换属性关键帧与缓动、
表达式、效果及全部参数、蒙版（模式/羽化/扩展/路径关键帧）、文本与动画器/选择器、
标记、渲染队列项数、素材引用计数。
输出：out/inspect/deep_<工程名>.json
用法：python scripts/audit_projects.py
注意：探针 JSX 放在无空格临时目录（AfterFX.exe -r 对含空格路径会静默失败）。
"""
import glob, json, os, subprocess, sys, tempfile, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import aebridge

PROBE = r"""
(function () {
  var OUT = __RESULT__;
  AE.writeFile(OUT, AE.J({stage:"start"}));
  var res = { ok: true };
  try {
    var f = new File(__PROJECT__);
    if (!f.exists) throw new Error("missing project");
    app.open(f);
    var p = app.project;
    res.project = {
      file: p.file ? p.file.fsName : null,
      num_items: p.numItems,
      bits_per_channel: p.bitsPerChannel,
      working_space: (function(){ try { return p.workingSpace; } catch(e){ return null; } })(),
      render_queue_items: p.renderQueue.numItems,
      footage_count: 0, comp_count: 0, folder_count: 0, solid_count: 0
    };
    res.items = [];
    for (var i = 1; i <= p.numItems; i++) {
      var it = p.item(i);
      var rec = { id: it.id, name: it.name, type: it.typeName, used_in: [] };
      if (it instanceof FootageItem) {
        res.project.footage_count++;
        rec.main_source = it.mainSource ? it.mainSource.matchName : null;
        rec.width = it.width; rec.height = it.height; rec.duration = it.duration;
        try { rec.footage_missing = it.footageMissing; } catch(e1){}
        try { rec.used_in_comp = it.usedIn ? it.usedIn.length : 0; } catch(e2){}
      }
      if (it instanceof CompItem) {
        res.project.comp_count++;
        rec.width = it.width; rec.height = it.height; rec.frame_rate = it.frameRate; rec.duration = it.duration;
        rec.bg_color = it.bgColor; rec.work_area_start = it.workAreaStart; rec.work_area_duration = it.workAreaDuration;
        rec.motion_blur = it.motionBlur; rec.shutter_angle = it.shutterAngle; rec.shutter_phase = it.shutterPhase;
        rec.frame_blending = it.frameBlending; rec.preserve_nested_frame_rate = it.preserveNestedFrameRate;
        rec.resolution_factor = it.resolutionFactor; rec.layers = [];
        var cm = it.markerProperty; rec.markers = [];
        if (cm) for (var mi = 1; mi <= cm.numKeys; mi++) rec.markers.push({ time: cm.keyTime(mi), comment: cm.keyValue(mi).comment });
        for (var j = 1; j <= it.numLayers; j++) {
          var l = it.layer(j);
          var lr = {
            name: l.name, id: l.id, match_name: l.matchName, enabled: l.enabled, solo: l.solo, locked: l.locked,
            shy: l.shy, guide_layer: l.guideLayer, adjustment_layer: l.adjustmentLayer, three_d: l.threeDLayer,
            null_layer: l.nullLayer, parent: l.parent ? l.parent.name : null,
            in_point: l.inPoint, out_point: l.outPoint, start_time: l.startTime, stretch: l.stretch,
            blending_mode: l.blendingMode, track_matte_type: l.trackMatteType,
            motion_blur: l.motionBlur, label: l.label, comment: l.comment,
            audio_enabled: l.audioEnabled, source_id: l.source ? l.source.id : null,
            source_name: l.source ? l.source.name : null,
            time_remap: false, props: [], effects: [], masks: [], markers: []
          };
          try { lr.time_remap = l.timeRemapEnabled; } catch(e3){}
          var tr = l.property("ADBE Transform Group");
          if (tr) {
            for (var ti = 1; ti <= tr.numProperties; ti++) {
              var tp = tr.property(ti);
              var pr = { name: tp.name, match_name: tp.matchName, keys: [], expression: null, expression_enabled: false, value: null };
              try { if (!tp.propertyType || tp.propertyType !== PropertyType.PROPERTY) continue; } catch(e4){}
              try { if (tp.numKeys > 0) {
                for (var ki = 1; ki <= tp.numKeys; ki++) {
                  var kv = { t: tp.keyTime(ki), v: tp.keyValue(ki), in_type: tp.keyInInterpolationType(ki), out_type: tp.keyOutInterpolationType(ki) };
                  try { var eIn = tp.keyInTemporalEase(ki); var eOut = tp.keyOutTemporalEase(ki);
                    kv.in_ease = []; kv.out_ease = [];
                    for (var ei = 0; ei < eIn.length; ei++) kv.in_ease.push([eIn[ei].speed, eIn[ei].influence]);
                    for (var eo = 0; eo < eOut.length; eo++) kv.out_ease.push([eOut[eo].speed, eOut[eo].influence]);
                  } catch(e5){}
                  pr.keys.push(kv);
                }
              } else { pr.value = tp.value; } } catch(e6){}
              try { if (tp.canSetExpression) { pr.expression = tp.expression; pr.expression_enabled = tp.expressionEnabled; } } catch(e7){}
              lr.props.push(pr);
            }
          }
          var fx = l.property("ADBE Effect Parade");
          if (fx) for (var k = 1; k <= fx.numProperties; k++) {
            var eff = fx.property(k);
            var er = { name: eff.name, match_name: eff.matchName, enabled: eff.enabled, params: [] };
            for (var q = 1; q <= eff.numProperties; q++) {
              var ep = eff.property(q);
              var epr = { name: ep.name, match_name: ep.matchName };
              try { if (ep.propertyType === PropertyType.PROPERTY) { epr.value = ep.value; epr.keys = ep.numKeys; } } catch(e8){}
              er.params.push(epr);
            }
            lr.effects.push(er);
          }
          var mp = l.property("ADBE Mask Parade");
          if (mp) for (var m = 1; m <= mp.numProperties; m++) {
            var mk = mp.property(m);
            var mr = { name: mk.name, mode: mk.maskMode, inverted: mk.inverted, feather: null, opacity: null, expansion: null, shape_keys: 0, shape_times: [] };
            try { mr.feather = mk.property("ADBE Mask Feather").value; } catch(e9){}
            try { mr.opacity = mk.property("ADBE Mask Opacity").value; } catch(e10){}
            try { mr.expansion = mk.property("ADBE Mask Offset").value; } catch(e11){}
            try { var shp = mk.property("ADBE Mask Shape"); mr.shape_keys = shp.numKeys; for (var sk = 1; sk <= shp.numKeys; sk++) mr.shape_times.push(shp.keyTime(sk)); } catch(e12){}
            lr.masks.push(mr);
          }
          if (l.property("ADBE Text Properties")) {
            try {
              var tdp = l.property("ADBE Text Properties").property("ADBE Text Document").value;
              lr.text = { text: tdp.text, font: tdp.font, font_size: tdp.fontSize, fill_color: tdp.fillColor, stroke_color: tdp.strokeColor, stroke_width: tdp.strokeWidth, tracking: tdp.tracking, justification: tdp.justification };
            } catch(e13){}
            try {
              var an = l.property("ADBE Text Properties").property("ADBE Text Animators");
              lr.animators = [];
              if (an) for (var ai = 1; ai <= an.numProperties; ai++) {
                var anim = an.property(ai);
                var ar = { name: anim.name, props: [], selectors: [] };
                var ap = anim.property("ADBE Text Animator Properties");
                if (ap) for (var api = 1; api <= ap.numProperties; api++) {
                  var app_ = ap.property(api); var apr = { name: app_.name, match_name: app_.matchName };
                  try { apr.value = app_.value; apr.keys = app_.numKeys; } catch(e14){}
                  ar.props.push(apr);
                }
                var sel = anim.property("ADBE Text Selectors");
                if (sel) for (var si = 1; si <= sel.numProperties; si++) {
                  var s = sel.property(si); var sr = { name: s.name, match_name: s.matchName, fields: [] };
                  for (var f2 = 1; f2 <= s.numProperties; f2++) {
                    var fp = s.property(f2); var fr = { name: fp.name, match_name: fp.matchName };
                    try { if (fp.propertyType === PropertyType.PROPERTY) { fr.value = fp.value; fr.keys = fp.numKeys; } } catch(e15){}
                    sr.fields.push(fr);
                  }
                  ar.selectors.push(sr);
                }
                lr.animators.push(ar);
              }
            } catch(e16){}
          }
          try {
            var lm = l.property("ADBE Marker");
            if (lm) for (var li = 1; li <= lm.numKeys; li++) lr.markers.push({ t: lm.keyTime(li), comment: lm.keyValue(li).comment });
          } catch(e17){}
          rec.layers.push(lr);
        }
      }
      res.items.push(rec);
    }
    res.usage = {};
    for (var ci = 0; ci < res.items.length; ci++) {
      var c = res.items[ci];
      if (!c.layers) continue;
      for (var li2 = 0; li2 < c.layers.length; li2++) {
        var sid = c.layers[li2].source_id;
        if (sid) { res.usage[sid] = (res.usage[sid] || 0) + 1; }
      }
    }
  } catch (e) { res.ok = false; res.error = String(e && e.message ? e.message : e); res.line = e && e.line; }
  try { AE.writeFile(OUT, AE.J(res)); } catch (eSer) { AE.writeFile(OUT, AE.J({ok:false, stage:"serialize", error:String(eSer && eSer.message ? eSer.message : eSer), line: eSer && eSer.line})); }
})();
"""

runtime = open(os.path.join(ROOT, "ae_runtime.jsx"), encoding="utf-8").read()
exe = aebridge.find_ae()
projs = sorted(glob.glob(os.path.join(ROOT, "out/flows/flow_*/*.aep"))) + [os.path.join(ROOT, "out/smoke/smoke.aep")]
os.makedirs(os.path.join(ROOT, "out/inspect"), exist_ok=True)
for p in projs:
    key = os.path.splitext(os.path.basename(p))[0]
    wd = tempfile.mkdtemp(prefix="aedeep_" + key + "_")
    jsx = os.path.join(wd, "probe.jsx")
    res_path = os.path.join(wd, "deep.json")
    if os.path.exists(res_path):
        os.remove(res_path)
    code = runtime + "\n" + PROBE.replace("__RESULT__", json.dumps(res_path.replace("\\", "/"))).replace("__PROJECT__", json.dumps(p.replace("\\", "/")))
    open(jsx, "w", encoding="utf-8").write(code)
    t0 = time.time()
    with open(os.path.join(wd, "ae.log"), "wb") as lf:
        subprocess.run([exe, "-noui", "-r", jsx], stdout=lf, stderr=subprocess.STDOUT, timeout=180)
    ok = os.path.exists(res_path)
    print(key, "ok" if ok else "NO RESULT", round(time.time() - t0, 1), flush=True)
    if ok:
        d = json.load(open(res_path, encoding="utf-8"))
        json.dump(d, open(os.path.join(ROOT, "out/inspect/deep_%s.json" % key), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
