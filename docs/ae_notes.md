# AE 无界面自动化实验台账（After Effects 2022 22.0x111 / 中文界面 zh_CN）

> 本文件记录在本机 **Adobe After Effects 2022** 上实跑得出的全部关键结论、崩溃边界、参数表与踩坑。
> 所有结论都有实跑依据：`AfterFX.exe -noui -r task.jsx` → `result.json`；渲染结果用 `ffprobe` + 抽帧像素断言验证。
> 复跑入口：
> - `python smoke_ae.py` —— 77 项操作全量冒烟（9 组，约 150 秒）
> - `python flows_ae.py` —— 需求文档 6 条典型流程 A~F 端到端验收（约 4~5 分钟）
> - `python -m pytest tests -q` —— 纯 Python 单测（54 项，约 5 秒，不启动 AE）

---

## 1. 批处理模型：怎么让 AE 无人值守执行脚本

| 项 | 实测结论 |
| --- | --- |
| 启动方式 | `AfterFX.exe -noui -r task.jsx`，脚本执行完 **AE 自动退出**；不需要 UI、CEP 扩展或插件签名 |
| 单次耗时 | 空跑/单条操作 6~17 秒；整条流程（多条批量）30~85 秒 |
| 失败判据 | **进程退出码不可信**（AE 崩溃或脚本报错时可能无 `result.json`，退出码也可能为 0/1）→ 一律以 `result.json` 的 `ok/results` 为准 |
| 任务结构 | `{"ops":[{"op":"C-01","params":{...}}], "open"?:路径, "new"?:true, "save"?:路径}` |
| 结果结构 | `{"ok", "ae_version", "results":[{"op","ok","data"|"error","line","ms"}], "saved", "meta":{num_items, project_file, dirty}, "ms"}` |
| 错误隔离 | 每条 op 包在 `undoGroup` 中，抛错被 `runOp` 捕获为 `{ok:false,error,line}`，**不损坏工程、不中断后续 op**（除非任务级失败如保存失败） |
| 沙箱 | 必须在真实桌面会话/无沙箱环境运行；沙箱内 AE 会被拦截或崩溃（本工具所有 AE/ffmpeg 调用均以 `dangerouslyDisableSandbox` 执行） |
| 脚本语言 | ExtendScript **ES3**：无 `JSON`、`forEach`、`trim`、`Array.indexOf` → 运行时自备 `R.J` 序列化与手写循环（R-09 曾因 `p.dims.indexOf` 报错，改手写 `hasDim`） |
| 任务拼接 | `aebridge.run_task` 把 `ae_runtime.jsx` + `AE.main(<task json>)` 拼成临时 `task.jsx` 交给 AE，再读回 `result.json` |

### 1.1 崩溃 / 不可用边界（实测）

| 现象 | 结论与对策 |
| --- | --- |
| `app.newProject()` 在 `-noui` 脚本内 **使 AE 崩溃**（不产出 result.json） | `R.main` 不再调用 `app.newProject()`。`task.new` 仅表示"不复用旧工程"；P-01 的 new 语义：工程为空视为新建，非空工程调用 new 报错 |
| `textLayer.property("ADBE Text Properties").property("ADBE Text Document").applyPreset(.ffx)` **崩溃** | T-08 改用内置文字动画预设库（`fade_in / fade_up / ...`，由运行时直接写 Animator + Selector） |
| `outputModule.setSettings({"Format": ...})` 抛错（**只读**） | 改用 `outputModule.applyTemplate(模板名)` |
| `layer.moveTo(数字)` 报 `INDEXED_GROUP` 错误 | 新增 `moveLayerToIndex(layer, comp, idx)`：用 `moveToEnd / moveToBeginning / moveTo(comp.layer(name))` 组合实现 |
| `Shape.inTangents` **getter 每次返回新数组**，`sh.inTangents.push(...)` 无效 | 顶点数与切线数不一致时 **AE 直接挂起直到超时**（M-07/M-08 曾 360 秒超时）→ 改为本地数组补全后一次性赋值 `sh.vertices / ins / outs` |
| `comp.saveFrameToPng` 是**异步**的 | 调用后需轮询文件落盘再读取（snap 已实现轮询） |
| `TextDocument.fauxBold` 等属性只读；缩进类属性不生效 | T-02 只写可写字段；T-07 Random Seed 不可写（返回 warnings 提示） |
| `wiggle` 幅度只接受标量（不接受数组） | E-03 对多维度属性只取 `amp[0]` 或标量 |
| `setValue(undefined)` 抛错 | 运行时不写 undefined 值 |
| 纯色层不能 time remap | L-07 对纯色层跳过/提示 |

### 1.2 属性路径与参数解析坑

- **`effects/CC Particle World/0016`**：数字段先按 matchName 后缀匹配（`-0016` 补零到 4 位），再退回序号。原因：序号 `0006` 命中组属性 `Producer`（`NO_VALUE`）导致取参数失败。
- **`canVaryOverTime=false` 的属性不能打关键帧**：CC Particle World 的 `Birth Rate (0004)` 不可打关键帧 → K-01 改对 `Velocity (0016)`、`Gravity (0018)` 打关键帧（流程 F 用 0016/0018 做速度与重力动画）。
- **V-01 语义参数名**：`fxSetSemantic` 先按语义名匹配，找不到回退查 `QUICK` 表（按 matchName 查语义名 → 参数 matchName）。例：`add_effect("ADBE Gaussian Blur 2", params={"blurriness":6})` 早先报"找不到参数"，补 QUICK 回退后通过。
- **V-08 效果引用失效**：删除/重建效果后旧引用失效，需缓存效果名再按名查找。
- **轨道遮罩**：`layer.trackMatteType` 直接赋值 + `matte.moveBefore(target)`（遮罩层必须在目标层上方）。
- **`Keylight View`** 取值 1~11；**CC Toner `blend`** 取值 0~1。

### 1.3 输出模板表（本机中文版实测）

`output_module(template=...)` 可用模板（中文名，运行时 `TEMPLATE_ALIAS` 做英文别名映射）：

| 模板名 | 说明 |
| --- | --- |
| `高品质` | QuickTime / ProRes 422（母版默认） |
| `无损` | AVI 无损 |
| `具有 Alpha 的高品质` | QuickTime 带 Alpha |
| `使用 Alpha 无损耗` | AVI 带 Alpha |
| `多机序列` / `Photoshop` | 序列输出 |
| `带有 Alpha 的 TIFF 序列` | TIFF 序列（带 Alpha） |
| `仅 Alpha` | 仅 Alpha 通道 |

- **本机无 H.264 输出模板** → `.mp4` 导出统一走：AE 渲染 ProRes 母版（`高品质`）→ `ffmpeg` 转 H.264/AAC + `+faststart`；`.mov/.avi` 直接输出 AE 母版；目录导出 PNG 序列（`_ffmpeg_frames`）。
- `ffmpeg` 在 Windows 下把输出路径中的 `\` 当转义符 → **所有 ffmpeg 输出路径统一 `.replace("\\","/")`**（`aecheck.extract_frames / frames_to_video`、`ae._ffmpeg_frames`）。曾因此导致 `motion_series` 只抽到 1 帧、frames=0。

---

## 2. Keylight 1.2 实测：参数生效但 -noui 渲染不生效 → 默认用「颜色键」抠像

这是本工具链最重要的一个"效果正确性"发现：

| 实验 | 结果 |
| --- | --- |
| Keylight 1.2 参数可写、读回 | ✅ 正常（Screen Colour / Gain / Balance / Clip Black/White / Shrink-Grow / Softness / Despill 等） |
| Keylight 渲染输出（snap 与渲染队列都试过，View 1~8 都试过） | ❌ **输出与输入完全一致，不产生抠像像素变化**；绿幕角点像素始终 `[20,178,63]`（纯绿），alpha 也不变 |
| 内置「颜色键」`ADBE Color Key` 同环境实测 | ✅ 生效：绿幕视频抠像后 corner(8,8) 变背景 `[19,25,52]`；人物衣服 `[39,80,189]` 保留、头部保留 |

**对策（已内置到运行时）：**

- R-01 `keylight_setup` 默认**直接添加内置「颜色键」**（`ADBE Color Key`，效果名即 AE 中文默认名 `颜色键`，由 `getFallbackKey / setFallbackKey / fallbackInfo` 管理），不再添加在 `-noui` 下不生效的 Keylight，产物里只有一个正常命名的抠像效果。参数：`tolerance`（默认 40）、`thin_edge`（默认 2）、`feather`（默认 6）。需要写入 Keylight 1.2 参数时显式传 `keylight=True`（或 `fallback=False`；`keylight=True` 且 `fallback` 不为 `False` 时同时挂颜色键）。
- R-02 `keylight_refine`：图层有 Keylight 时写入 Keylight 参数；有颜色键时同步 `clip_black / clip_white → 容差 (clip_white - clip_black) * 0.45`（clamp 到 `5~90`）、`thin_edge = 2 + shrink_grow`、`feather = softness * 8`。
- R-03 `keylight_despill` / R-04 `keylight_masks`：只在图层已有 Keylight 时写入对应参数；纯颜色键模式下不新建 Keylight，返回 `note` 说明颜色键不含溢色 / 内外遮罩参数（遮罩请用图层蒙版 M-01）。
- 流程 E 的验收新增硬断言：**原绿幕区域 (t=0.7, 240,40 附近 40×30) 必须显示为背景色（与底图差 < 45/55 且不偏绿）**，防止"检查通过但画面仍是绿色"。

**内置颜色键参数 matchName**：`主色 0001`（RGBA）、`颜色容差 0002`、`薄化边缘 0003`、`羽化边缘 0004`。

**其他可用的内置键控效果**（本机 AE 22.0 已确认存在）：

| 效果 | matchName | 备注 |
| --- | --- | --- |
| 线性颜色键 | `ADBE Linear Color Key2` | 视图 0002 / 主色 0003 / 匹配颜色 0004 / 匹配容差 0005 / 匹配柔和度 0006 / 主要操作 0007 |
| 颜色差异键 | `ADBE Color Difference Key` | |
| 提取 | `ADBE Extract` / `ADBE ATG Extract` | |
| 键控清理器 | `ADBE KeyCleaner` | |
| 亮度键 | `ADBE Luma Key` | V-09 使用 |

---

## 3. 未安装插件与内置等价实现

本机未安装 Deep Glow、VC Color Vibrance、Trapcode Particular。运行时对 V-05 / V-06 / V-08 采用**内置等价实现**并在返回中注明 `engine` / `note`，若检测到插件则优先用插件（`engine="plugin"`）：

| 操作 | 插件（缺失） | 内置等价实现 | 返回标记 |
| --- | --- | --- | --- |
| V-06 Deep Glow 发光 | Deep Glow | 内置「发光」`ADBE Glo2`（threshold/radius/exposure/blend 映射到 0002/0003/0004/0006） | `engine: "builtin_glow_fallback"` |
| V-08 VC Color Vibrance 上色 | VC Color Vibrance | 内置「自然饱和度」`ADBE Vibrance` + 必要时「亮度/对比度」`ADBE Brightness & Contrast 2` | `engine: "builtin_vibrance_fallback"` |
| V-05 粒子物理/辅助系统 | Particular Aux | 辅助层 + 第二个 CC Particle World 作为辅助发射器 | `aux.note: "内置 AE 无 Particular Aux 系统，用第二层 CC Particle World 作为辅助粒子发射器"` |
| V-02~V-04 粒子 | Particular | 内置 `CC Particle World`（发射器 / 外观 / 贴图与时间采样） | `CC Particle World` 各参数语义名映射 |

---

## 4. 跟踪 / 稳定 / 蒙版数据（Python 侧 aetrack / aemask）实测

需求文档中的 R-05（点跟踪）、R-07（稳定）、R-08（蒙版跟踪）、R-09（人脸跟踪）、R-10（平面摄像机跟踪）在 AE `-noui` 下无法靠原生跟踪面板完成，本工具链的做法是：**Python 侧（OpenCV / fontTools）计算数据 → 写成 AE 关键帧/蒙版**（R-06/R-07/R-08/R-09/R-10 运行时操作）。

### 4.1 合成测试素材与实测误差（`assets_ae.py` 生成，真值落盘 `*_truth.json`）

| 素材 | 内容 | 算法 | 实测误差（`tests/test_aetrack.py` 同源） |
| --- | --- | --- | --- |
| `track_frames/` + `track.mp4`（30 帧） | 模糊噪底 + 红球 r=15，x=50+8i，y=90+25·sin(0.35i) | `track_point`（模板匹配 21px，`TM_CCOEFF_NORMED`） | 最大误差 **1.1 px**；score 全程 ≈1.0 |
| 同上 | 同上 | `mask_track`（矩形模板 28px，返回相对首帧 dx/dy） | 最大误差 **1.1 px**（模板 24~32px 稳定；40px 会漂移） |
| `planar_frames/` + `planar.mp4`（20 帧，420×300） | 几何纹理平面，roi=[60,30,200,120]，x=160+2i，y=90+1.5i，rot=5·sin(0.3i)，sc=1+0.04·sin(0.2i) | `planar_track`（ORB + BF + RANSAC，估计相似变换） | 20/20 成功；xy 最大 **0.63 px**；旋转 **0.76°**；缩放 **0.0103** |
| 同上 | 同上 | `track_flow`（LK 光流，win=31） | 最大误差 **0.64 px**（纯色无纹理的红球不适合 LK：背景静态会"抢走"光流，这是算法特性，非缺陷） |
| `shake_frames/` + `shake.mp4`（24 帧，400×260） | 纹理图 warpAffine 抖动，真值为相对第 0 帧的 dx/dy/rotation/scale | `stabilize`（goodFeaturesToTrack + LK + `estimateAffinePartial2D` + RANSAC） | dx 最大 **0.28 px**、dy **0.20 px**、旋转 **0.018°**、缩放 **0.0006**；每帧内点 194~223 |
| `face_frames/` + `face.png`（20 帧） | skimage astronaut 170px 脸，每帧 +4px x、+1px y | `detect_faces`（Haar `haarcascade_frontalface_default`，`scale_factor=1.05, min_neighbors=4, min_size=(24,24)`，缺帧线性插值） | 20/20 检测；cx 误差 ≤ **1.0 px**、cy ≤ **1.5 px**；cx 总位移 76px 与真值一致 |

### 4.2 符号与坐标系约定

- 屏幕坐标 **y 向下**；旋转 `rotation` 以**顺时针为正**（与 AE 一致）：`rot = atan2(-b, a)`（`estimateAffinePartial2D` 矩阵 `[[a,b,tx],[-b,a,ty]]` 约定）。
- `stabilize` 真值定义为**相对第 0 帧**的差值（素材生成时已按此修正）。
- `stabilize_correction(motion, center|width/height, base_scale, apply_rotation, apply_scale)`：位置 = `center - (dx,dy)`；旋转 = `-rotation`；缩放 = `base_scale / scale` 并 clamp 到 `0.5~2.0`（防异常）。
- `times` 参数（所有跟踪函数通用）：**先逐帧跟踪，再按 times 抽样**（`_sample`）。早期版本直接跳帧匹配，稀疏 times 下目标位移超过搜索窗会跟丢（如 `times=[0,0.5,1.0]` 时 x 只走到 57.5 而非 170），已修复；`times` 超出素材时长时 clamp 到首/末帧。
- `detect_faces` 默认参数不能过严：初始 `scale_factor=1.1, min_neighbors=5, min_size=(30,30)` 对 170px 小脸检测不到 → 调整为 `1.05 / 4 / (24,24)`。
- `track_point` 默认 `update_template=False`（固定首帧模板）；目标外观变化大时可开 `update_template=True`。

### 4.3 文字轮廓（M-07）与自动追踪（M-08）

| 项 | 实测 |
| --- | --- |
| `aemask.text_outlines("AE", font="yahei-bold", size=64, x=40, y=130)` | 3 个轮廓（A 外轮廓 `add` + A 内孔 `subtract` + E `add`），23 个点，bbox `[40.38, 81.59, 82.0, 48.41]`，字体 `msyhbd.ttc` |
| 字体别名 | `yahei → msyh.ttc`、`yahei-bold → msyhbd.ttc`、`simhei / simsun / ...`；也可直接传字体文件路径；找不到抛 `FileNotFoundError` |
| 对齐 | `align="left"` 左缘 = x；`center` 以 x 居中；`right` 右缘 ≈ x（误差 <3px，字形右侧留白所致） |
| 多行 | `lines=["A","B"]` 或文本含 `\n`：逐行按 `line_spacing` 排列，行 baseline 递增，返回 `lines` 明细 |
| 嵌套孔洞 | `_assign_modes` 按嵌套深度奇偶判定 `add/subtract`（`DecomposingRecordingPen` 展开复合字形） |
| `aemask.auto_trace(shape_alpha.png)` | 4 个轮廓（`add, add, add, subtract`），54 点，bbox `[46, 47, 250, 114]`，`area_ratio=0.16851` |
| `min_area` | 作用于外轮廓（`add`）；孔洞（`subtract`）按 `min_area * 0.2`（下限 4px²）保留 |
| `mode="luma"` | Otsu 自动阈值（或显式 `threshold`）；`invert=True` 反相；彩色图 `channel` 选通道；`blur` 高斯去噪 |
| `epsilon` | `approxPolyDP` 简化：shape_alpha 从 0.8→3.0 时点数 60→34，轮廓数不变 |
| 与 AE 对接 | `AE.mask_from_text(...)` / `AE.mask_from_image(...)` 计算轮廓后分别以 `M-07` / `M-08` 提交，运行时 `R.applyContours` 写成蒙版（`addMask` 逐轮廓，默认前缀「文字轮廓 / 追踪轮廓」，可用 `prefix` 覆盖） |

---

## 5. 关键帧与效果参数速查（实测）

| 主题 | 结论 |
| --- | --- |
| K-05 速度曲线 `keyframe_curve` | 不传 `key_index` 默认取第 1 个关键帧并采样整段曲线 → 想改某关键帧的影响量必须显式传 `key_index`（流程 B 用 `key_index=2, influence=70, samples=8`） |
| K-04 缓动 | `mode="easy_ease"` 等写 `KeyframeEase`；`keyframe_ease` 对多关键帧可用 `key_indexes` |
| K-01 关键帧 | `add_keyframe(comp, layer, prop, time, value, mode)`；`prop` 可为语义名（`position/opacity/rotation/scale`）或 `effects/<效果名>/<参数>` 路径 |
| M-05 多蒙版 | `create` 里的 `shape` 必须是完整 spec 字典（如 `{"type":"ellipse","center":[160,70],"size":[50,30]}`），传字符串 `"ellipse"` 会因缺 center/size 报错 |
| M-04 蒙版动画 | `mask_animate(keys=[{"time":..,"shape":spec}])` 逐关键帧写 `Mask Path` |
| M-06 轨道遮罩 | `track_matte(comp, layer, matte, type="alpha")`，类型 `alpha / alpha_inverted / luma / luma_inverted / none` |
| M-09 蒙版转属性 | `mask_to_property(..., target_prop="position"|"shape")`，`mode="vertex"` 取指定顶点 |
| T-01 文字 | 点文本 `kind="point"` / 段落文本 `kind="box"`（`box_size=[w,h]`，缺省为合成 60%×30%）；`position` 为图层锚点位置 |
| T-02 字符样式 | 字号/字体/填充色/描边色/描边宽/字距/行距/倾斜/描边置于填充之上等 |
| T-06/T-07 文字动画 | `text_animator` 建 Animator（properties 可含 opacity/position/scale/rotation）；`text_selector(units="percent"|"index", shape="square|ramp_up|ramp_down|triangle|round|smooth", ease_high/ease_low)`；T-07 Random Seed 不可写（返回 warnings） |
| T-08 预设 | 内置预设库（`fade_in / fade_out / typewriter / slide_in / fade_up / scale_in / pop_in / wave / random_fade / blur_in / tracking_in / drop_in`），不再调用 `applyPreset`（崩溃）；动画器缺省用语义化中文名（淡入/打字机/向上淡入…），可用 `name` 覆盖（流程 D 传 `副标题入场`） |
| E-03/E-04/E-05/E-06 | `wiggle(freq, amp, octaves, seed)`；`random(min,max,seed,round,timeless)`；`time` 驱动 `mode="linear|sine|cosine|loop"`（loop → `loopOut("cycle")`），表达式省略 `×1 / +0` 等恒等项（如 `time`、`20 * Math.sin(time * Math.PI * 2)`）；`index` 驱动 `index` / `index * multiplier` / `index * multiplier + offset` 或自定义 `formula`；表达式写入 `property.expression` 并可 `enabled` 开关 |
| E-07 表达式控制器 | `add_controller(type="slider", name, value)` 加「滑块控制」到图层，`bind_controller` 把目标属性表达式指向该滑块（仅当 `multiplier≠1` 或 `offset≠0` 时追加运算；流程 G6 实测 Amount=60 生效） |
| V-01 效果管理 | `add_effect / set_effect / remove_effect / list_effects`；语义参数表覆盖常用内置效果（高斯模糊 `blurriness`、发光、填充、投影、自然饱和度等） |
| V-09 亮度键 | `luma_key(key_type="darker|lighter|...", threshold, tolerance, ...)` |
| O-01/O-02/O-03 | 渲染队列：`render_queue_add(resolution, quality, time_span)` → `output_module(file, template)` → `render_queue_render()`；`rq.timeSpanStart/Duration` 直接赋值 |
| O-04 | `verify_output()` 检查队列输出文件存在与大小；深度校验用 `aecheck.verify_media`（ffprobe） |

---

## 6. 验收数据（实跑结果）

### 6.1 全量冒烟（77 项操作）

`python smoke_ae.py` → `out/smoke/smoke_report.json`：

```
{"ok": true, "covered": 77, "total": 77, "missing": [], "failed": [], "elapsed": 89.2}
```

9 组：G1 项目/素材/合成 13 ops、G2 图层 15、G3 关键帧 10、G4 蒙版 10、G5 文字 8、G6 表达式 8、G7 抠像与跟踪 9、G8 特效 13、G9 渲染队列 4；另加 R-05 由 Python 侧记录 1 行。

### 6.2 六条典型流程（A~F）

`python flows_ae.py` → 各流程 `out/flows/flow_x/report.json` + 汇总 `out/flows/summary.json`（验收断言均为渲染后的像素/媒体探针，不是"接口返回成功"）。

**最近一次全量实跑（痕迹清理后，总 4 分 22 秒）：A 35.9s / B 32.9s / C 41.6s / D 37.2s / E 78.6s / F 36.3s，全部 `ok=true`、`failed_checks=[]`**（A 6 项断言、B 9 项、C 6 项、D 4 项、E 12 项、F 6 项）：

| 流程 | 覆盖操作 | 核心断言（机器验证） |
| --- | --- | --- |
| A 基础成片 | P-01→P-02→C-01→C-03→L-02/L-03→T-01/T-02→O-01~O-04 | H.264 320×180 30fps 时长 1.5s、工程存在、音轨 aac、标题黄色像素 2339、中心亮度提升 |
| B 关键帧动画 | C-01→P-02→C-03→K-01→K-04/K-05→K-09→O-01~O-04 | 关键帧探针、K-05 影响=70、0→0.5s 段曲线单调、红色质心在 t=0.5 落在 (160,50)±8 且沿运动方向、`motion_series` 平均运动能量 >0.5 |
| C 蒙版/遮罩转场 | C-03→M-01/M-03→M-04/M-06→O-03 | 中心露出素材、蒙版外为背景、t=1.4 角部亮度提升、Alpha 遮罩中心非黑/角落≈黑 |
| D 文字动画 | T-01~T-03→T-06/T-07→K-04→O-03 | 黄色像素随字符显现递增、完成后稳定、副标题蓝色像素 t=0.1<10 且 t=2.2>40 |
| E 抠像跟踪合成 | P-02→R-01~R-04→R-05/R-06→R-10→V-06/V-10→O-03 | 绿幕角点变背景色、原绿幕区域显示背景（与底图差<45 且不偏绿）、衣服蓝色保留、点跟踪 10 采样点 x 误差<4px、跟踪标记在 t=0.5 落在真值 ±22px 窗口、R-10 空对象/摄像机/Badge 父级与关键帧误差<6px、附着文字已渲染 |
| F 粒子特效 | C-01→V-02~V-05→K-01→O-03 | 非黑占比>2%、t=0.9 比 t=0.1 粒子多 1.3 倍、高亮彩色像素、K-01 采样值起伏>0.15、`motion_series` 平均 >0.15 |

### 6.3 纯 Python 单测

`python -m pytest tests -q` → **63 passed**（约 5 秒）：操作目录 77 项完整性（Python API / JSX 运行时双向覆盖、防痕迹回归）、`ae.py` 声明式 API（mock 桥接，含批量、错误、M-07/M-08 轮廓载荷、R-01 颜色键参数透传）、`aecheck`（ffprobe 校验/抽帧/像素指标/序列/联系表/音视频合成）、`aetrack`（5 类跟踪算法与真值对比、times 抽样）、`aemask`（文字轮廓/自动追踪/对齐/多行/参数）、`ae_mcp`（MCP 工具离线校验）。

---

## 7. 踩坑清单（按出现顺序）

1. 沙箱内 AE 被杀/崩溃 → AE 与 ffmpeg 命令必须真实桌面会话执行。
2. `app.newProject()` 崩溃 → 删除运行时调用，改为 `task.new` 语义。
3. `[C-03] moveTo ... 父级不是 INDEXED_GROUP` → `moveLayerToIndex` 组合移动。
4. `motion_series` frames=0 → ffmpeg 输出路径正斜杠。
5. K-05 不传 `key_index` 采样整段曲线导致断言误判 → 显式 `key_index` 且只检查目标段。
6. `[R-03] 颜色格式无效: 60` → despill 参数应传 `suppress=1, suppression_balance=50, suppression_amount=80, colour_correction={...}`。
7. 流程 F `[K-01] canVaryOverTime 为 false`（Birth Rate 0004）→ 改对 Velocity 0016 / Gravity 0018 打关键帧。
8. `CC Particle World-0006 NO_VALUE` → `findInGroup` 数字段按 matchName 后缀匹配。
9. 冒烟 G4 超时 360s → 定位 M-07/M-08 挂起 → `shapeFromSpec` path 分支 `inTangents` 本地数组一次性赋值。
10. 冒烟 `R-09 函数 p.dims.indexOf 未定义` → ES3 手写 `hasDim`。
11. 冒烟 `V-01 高斯模糊 找不到参数: blurriness` → `fxSetSemantic` 回退 QUICK 表。
12. `detect_faces` 默认参数过严 → 改 `scale_factor=1.05, min_neighbors=4, min_size=(24,24)`。
13. `planar_track` `'cv2.KeyPoint' object is not subscriptable` → 用 `k.pt`。
14. 稳定旋转符号反了、shake 真值非相对第 0 帧 → `atan2(-b, a)` 与真值改为相对第 0 帧。
15. `mask_track` 40px 模板漂移 → 素材红球放大到 r=15、背景高斯模糊；测试用 24~32px 模板，且 `(x,y)` 是**中心**而非左上角（传左上角会整体偏半个模板）。
16. 流程 E 抠像检查在回退前"通过"但画面实际是绿色 → 新增"原绿幕区域显示为背景色"断言 + Keylight 回退颜色键。
17. `track_point` 稀疏 `times` 跳帧跟丢（IndexError / x 偏小）→ 改为逐帧跟踪后 `_sample` 抽样；`stabilize` 返回 `filled` 也接入抽样。
18. `aecheck.verify_media` 对纯音频文件误报"无视频流" → 无视频且有音频且未要求视频规格时视为合法。
19. `contact_sheet` 标签中文显示为 `???`（cv2.putText 不支持中文）→ 仅影响联系表标签，不影响数据。
20. 流程 F 的辅助粒子层（第二层 CC Particle World）不写 Producer Position 时默认 `(0,0)` 从角落发射、Death Size 默认 0.25 → 显式给 `position_x/y`、`birth_size/death_size` 并提高 Birth Rate，否则非黑占比断言不达标。
21. 产物自动化痕迹（`内置抠像回退`、`预设 fade_up`、`AuxEmitter`、`空 1` 素材名、表达式 `* 1 + 0` 包装）会被懂 AE 的人一眼看出 → 运行时默认语义化 + 流程脚本统一作品命名 + 表达式去恒等包装，见 `docs/artifact_audit.md` §7 清理记录。
