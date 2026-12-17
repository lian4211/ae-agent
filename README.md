# ae-agent —— 驱动 Adobe After Effects 的 Agent 工具链

> 让 AI Agent（或任何脚本）通过 **Python 声明式 API + AE 无界面批处理桥**，全自动驱动 After Effects 完成工程构建、关键帧动画、蒙版、文字、表达式、抠像跟踪、特效与渲染导出，并用 **ffprobe + 抽帧像素断言** 做机器验证。

覆盖《AE-Agent 工具操作目录需求》全部 **77 项操作**（2.1 项目素材 ~ 2.10 渲染导出，共 10 组）：
- **声明式**：`ae.AE` 的每个方法对应一个操作 ID，链式/批量描述流程；`with a.batch():` 把多条操作打包进一次 AE 启动（6~17 秒/次）。
- **真实执行**：所有操作在真实 AE 中执行（`AfterFX.exe -noui -r task.jsx`），不是模拟或文档生成。
- **可观测**：每条操作返回结构化结果 `{op, ok, data|error, line, ms}`；任务级 `result.json` 记录版本/工程/耗时。
- **可回退**：每条操作在 `undoGroup` 内执行，失败不损坏工程；不默认删除未指定素材/图层，破坏性操作需显式参数。
- **可验证**：每条典型流程都有渲染后像素/媒体探针断言；全量冒烟 77/77 通过；纯 Python 单测 63 项。

## 架构

```
Python 声明式 API（ae.py：77 项操作 → 方法）
        │  批量上下文 with a.batch()  /  单条调用
        ▼
aebridge.py ── 写 task.jsx（ae_runtime.jsx + AE.main(task)）──▶ AfterFX.exe -noui -r task.jsx
        │                                                             │
        │                                                             ▼
        │                                                 AE 运行时 R.OPS["P-01".."O-04"]（ExtendScript ES3）
        │                                                 每个 op 包在 undoGroup，捕获错误 → result.json
        ▼                                                             │
   result.json ◀──────────────────────────────────────────────────────┘
        │
        ├──▶ aecheck.py（ffprobe 校验 / 抽帧 / 像素统计 / SSIM / 运动能量 / 联系表 / 音视频合成）
        ├──▶ aetrack.py（点跟踪 / 光流 / 稳定 / 蒙版跟踪 / 人脸 / 平面跟踪 → 数据交 R-06~R-10 写入 AE）
        └──▶ aemask.py（文字字形轮廓 M-07 / 自动追踪 M-08 → 运行时 R.applyContours 写成蒙版）
```

## 模块一览

| 文件 | 职责 |
|---|---|
| `ae.py` | 核心声明式 API：`OP_CATALOG`（77 项操作目录）+ `AE` 类（`new_project / import_footage / new_comp / add_layer / add_keyframe / mask_* / text_* / expr_* / keylight_* / particle_* / render / apply_tracking ...`）。支持单条调用、`with a.batch():` 批量、`OpError` 结构化异常、`render()` 端到端导出（`.mp4` 走 ProRes 母版 + ffmpeg 转码，目录导出 PNG 序列） |
| `ae_runtime.jsx` | AE 侧运行时（约 158KB，ES3）：`R.OPS["P-01".."O-04"]` 76 项 + 工具层（颜色/属性路径/关键帧/缓动/曲线/形状 spec/文字样式/模板别名/undo group/错误捕获） |
| `aebridge.py` | Python 侧桥：`find_ae`（`AE_EXE` 环境变量或常见安装位置）、`run_task(task, timeout, keep)` → 写临时 `task.jsx` → 启动 AE → 读 `result.json`；自动清理临时目录 |
| `aecheck.py` | 机器验证：`verify_media`（ffprobe：存在/大小/时长/编码/分辨率/帧率/帧数/音频流/问题列表）、`extract_frames`、`pixel / region_stats / diff_stats / ssim / alpha_stats`、`motion_series`、`contact_sheet`、`check_png_sequence`、`frames_to_video`、`concat_audio` |
| `aetrack.py` | 跟踪算法：`track_point`（模板匹配）、`track_flow`（LK 光流）、`stabilize`（特征+RANSAC 相似变换）、`stabilize_correction`、`mask_track`、`detect_faces`（Haar+插值补帧）、`planar_track`（ORB/SIFT+RANSAC）、`summarize` |
| `aemask.py` | 轮廓生成：`text_outlines`（fontTools 字形轮廓，含孔洞 add/subtract 判定、对齐/多行/字距）、`auto_trace`（alpha 或 luma 追踪，外轮廓 add / 孔洞 subtract）、`simplify_points`、`resolve_font` |
| `assets_ae.py` | 生成 `assets/` 测试素材与真值：PNG 序列、WAV、色条视频、绿幕视频、跟踪红球、抖动纹理、人脸、平面、形状图、渐变底 |
| `flows_ae.py` | 需求文档 6 条典型流程 A~F 端到端验收（`python flows_ae.py [a b ...]`），输出 `out/flows/<flow>/report.json` + `.aep` + `.mp4` + 联系表 |
| `smoke_ae.py` | 77 项操作全量冒烟（9 组，`python smoke_ae.py`），输出 `out/smoke/smoke_report.json` |
| `ae_mcp.py` | MCP 服务（stdio）：`ae_ops / ae_run_ops / ae_info / ae_render / ae_verify / ae_track / ae_text_outlines / ae_auto_trace / ae_flow / ae_smoke` |
| `docs/op_catalog.md` | 操作目录 77 项 ↔ Python API 对照表（编号 / 操作 / 方法签名 / 运行时 / 说明） |
| `docs/ae_notes.md` | 实验台账：批处理模型、崩溃边界、模板表、Keylight 不生效与默认颜色键抠像、参数速查、跟踪/轮廓实测误差、踩坑清单 |
| `docs/github_compare.md` | 与 GitHub 现有 AE 自动化项目（after-effects-mcp 系 / nexrender / aerender 等）的能力与原理对比、可借鉴点 |
| `docs/artifact_audit.md` | 产物成分与自动化痕迹审计：重新打开 7 个 `.aep` 核对可编辑成分；§7 记录痕迹清理结果（默认颜色键/语义化命名/去表达式包装） |
| `tests/` | 纯 Python 单测 63 项（操作目录完整性、API 离线行为、aecheck、aetrack、aemask、MCP、防痕迹回归），约 5 秒，不启动 AE |
| `scripts/check_md5.py` + `docs/baseline.md5` | 基线源码 MD5 清单与核对脚本 |

## 快速开始

**环境要求**：Windows、Adobe After Effects 2022（本工具在 22.0x111 中文版实测；不分发也不修改 AE）、Python 3.10+、FFmpeg/ffprobe 在 PATH（或用 WinGet 安装）。
Python 依赖：`numpy`、`opencv-python`、`Pillow`、`fonttools`、`scikit-image`（`aecheck.ssim` 可选）、`mcp`（仅 MCP 服务需要）。

```bash
# 1. 指定 AE 路径（默认自动探测常见安装目录）
set AE_EXE=D:\AE\Adobe After Effects 2022\Support Files\AfterFX.exe

# 2. 生成测试素材（已随仓库提供，可复现）
python assets_ae.py

# 3. 77 项全量冒烟（真实 AE，约 90 秒）
python smoke_ae.py

# 4. 六条典型流程 A~F 端到端验收（真实 AE，约 4~5 分钟）
python flows_ae.py            # 或 python flows_ae.py a e

# 5. 单元测试（纯 Python，不启动 AE，约 5 秒）
python -m pytest tests -q
```

> 在沙箱/受限终端中 AE 会被拦截或崩溃，需在真实桌面会话运行（本工具所有 AE 调用都以非沙箱方式执行）。

### 最小声明式示例

```python
import ae, aecheck

a = ae.AE(project="out/demo.aep")
a.new_project()                                                      # P-01
a.import_footage("assets/clip.mp4")                                  # P-02
a.new_comp("Main", width=640, height=360, frame_rate=30, duration=2) # C-01
with a.batch() as b:                                                 # 一次启动执行 7 条操作
    b.add_solid("Main", name="bg", width=640, height=360, color="#102040")        # L-01
    b.add_to_timeline("Main", "clip.mp4")                                         # C-03
    b.transform_layer("Main", "clip.mp4", scale=[60, 60])                         # L-02
    b.add_text_layer("Main", "Hello AE", name="title", font_size=48,
                     fill_color="#FFD24A", position=[60, 80])                     # L-01/T-02
    b.add_keyframe("Main", "title", "position", 0, [60, 80])                      # K-01
    b.add_keyframe("Main", "title", "position", 1.5, [360, 80], mode="easy_ease") # K-01 + K-04
    b.motion_blur("Main", layer="title")                                          # K-09
print(a.last_results[0]["data"]["name"])                             # 结构化观测结果
res = a.render("Main", "out/demo.mp4")                               # O-01→O-04
print(aecheck.verify_media("out/demo.mp4", {"width": 640, "height": 360, "fps": 30})["ok"])
```

### 原始操作列表（aebridge 直连）

```python
import aebridge
r = aebridge.run_task({
    "new": True, "save": "out/raw.aep",
    "ops": [
        {"op": "C-01", "params": {"name": "main", "width": 320, "height": 180, "duration": 1}},
        {"op": "L-01", "params": {"comp": "main", "type": "solid", "name": "bg", "color": "#102040"}},
    ],
})
print(r["ok"], [x["op"] for x in r["results"]])
```

### MCP 服务

```bash
pip install mcp
python ae_mcp.py        # stdio 传输，可在 MCP 客户端中注册
```

对外暴露 10 个工具：`ae_ops`（目录查询）、`ae_run_ops`（原始操作批处理）、`ae_info`、`ae_render`、`ae_verify`、`ae_track`、`ae_text_outlines`、`ae_auto_trace`、`ae_flow`、`ae_smoke`。

## 操作目录（77 项）

| 分组 | 数量 | 编号 | 典型 API |
|---|---|---|---|
| 2.1 项目与素材管理 | 6 | P-01~P-06 | `new_project / import_footage / import_sequence / interpret_footage / replace_footage / organize_items / save_project` |
| 2.2 合成与时间线基础 | 6 | C-01~C-06 | `new_comp / comp_from_footage / add_to_timeline / set_work_area / preview_control / preview_display` |
| 2.3 图层基础操作 | 8 | L-01~L-08 | `add_layer / add_solid / add_text_layer / add_shape_layer / add_null / add_adjustment_layer / add_camera / add_light / transform_layer / set_layer_props / layer_timing / edit_layer / layer_switches / layer_time_props / parent_layer` |
| 2.4 关键帧与动画 | 9 | K-01~K-09 | `add_keyframe(s) / remove_keyframe / clear_keyframes / modify_keyframe / navigate_keyframe / keyframe_ease / keyframe_curve / motion_sketch / smooth_path / auto_orient / motion_blur` |
| 2.5 蒙版与遮罩 | 9 | M-01~M-09 | `mask_create / mask_edit / mask_props / mask_animate / mask_modes / track_matte / mask_from_text / mask_from_image / mask_to_property` |
| 2.6 文字 | 8 | T-01~T-08 | `text_create / text_style / text_info / text_paragraph / text_path / text_path_options / text_animator / text_selector / text_preset` |
| 2.7 表达式 | 7 | E-01~E-07 | `set_expression / pick_whip / expr_wiggle / expr_random / expr_time / expr_index / add_controller / bind_controller` |
| 2.8 抠像与跟踪 | 10 | R-01~R-10 | `keylight_setup / keylight_refine / keylight_despill / keylight_masks / ae.track_point / apply_tracking / apply_stabilization / apply_mask_track / apply_face_track / apply_camera_track` |
| 2.9 特效与插件 | 10 | V-01~V-10 | `add_effect / set_effect / remove_effect / list_effects / particle_emitter / particle_appearance / particle_texture / particle_physics / deep_glow / cc_toner / color_vibrance / luma_key / quick_effect` |
| 2.10 渲染导出 | 4 | O-01~O-04 | `render_queue_add / output_module / render_queue_render / render / verify_output` |

完整签名与说明见 [`docs/op_catalog.md`](docs/op_catalog.md)。

## 验收对照（需求文档第 4 节）

| 验收项 | 实现方式 | 证据 |
|---|---|---|
| **覆盖性** 77 项 | `OP_CATALOG` 77 项 ↔ `R.OPS` 76 项（R-05 为 Python 侧 `aetrack`）↔ Python 入口双向覆盖 | `tests/test_catalog.py`；`smoke_ae.py` 覆盖 77/77 |
| **可执行性** 在 AE 中真实执行 | 所有操作经 `AfterFX.exe -noui -r` 在真实 AE 22.0 执行并产出 `.aep`/渲染文件 | 冒烟 9 组 77 ops 全过；流程 A~F 产出 `.mp4` |
| **可编排性** 典型流程 | 6 条流程 A~F 按需求文档操作顺序串联；`with a.batch():` 一次提交多条操作 | `flows_ae.py` 各 `report.json` 的 `ops` 列表 |
| **可观测性** 结构化结果 | 每条操作 `{op, ok, data|error, line, ms}`；任务 `{ok, ae_version, results, saved, meta, ms}`；失败抛 `OpError(op, result)` 或 `raise_on_error=False` 返回错误字典 | `tests/test_ae_api.py` |
| **可回退性** | 每条 op 在 `undoGroup` 中执行，抛错被捕获不中断后续 op、不损坏工程；不默认删除未指定素材/图层；破坏性操作需显式参数（如 `replace_existing=True`、`clear_existing=True`、`remove_effect` 需指定效果名） | `tests/test_ae_api.py`；`docs/ae_notes.md` §1 |
| **效果正确性** | 渲染后用 ffprobe + 抽帧像素/运动能量/质心/误差断言（不是"接口返回成功"）；流程 E 专门断言绿幕被真正抠除、主体保留 | `out/flows/*/report.json` 的 `checks`；`tests/test_aetrack.py`、`tests/test_aemask.py` 与真值对比 |

### 实跑结果（本机 AE 2022 22.0x111）

- **全量冒烟** `python smoke_ae.py`：`{"ok": true, "covered": 77, "total": 77, "missing": [], "failed": [], "elapsed": 89.2}`
- **六条典型流程** `python flows_ae.py`：A / B / C / D / E / F 全部 `ok=true`（各流程断言见 `out/flows/summary.json` 与 `out/flows/flow_x/report.json`）
- **单元测试** `python -m pytest tests -q`：`63 passed`

| 流程 | 覆盖操作 | 核心断言 |
|---|---|---|
| A 基础成片 | P-01→P-02→C-01→C-03→L-02/L-03→T-01/T-02→O-01~O-04 | H.264 320×180 30fps 1.5s、工程存在、音轨 aac、标题黄色像素、中心亮度提升 |
| B 关键帧动画 | C-01→P-02→C-03→K-01→K-04/K-05→K-09→O-01~O-04 | K-05 影响=70、曲线 0→0.5s 单调、红色质心落点、`motion_series` 运动能量 |
| C 蒙版/遮罩转场 | C-03→M-01/M-03→M-04/M-06→O-03 | 中心露出素材、蒙版外为背景、Alpha 遮罩中心非黑/角落≈黑 |
| D 文字动画 | T-01~T-03→T-06/T-07/T-08→K-04→O-03 | 文字像素随字符显现递增、完成后稳定、副标题按预设出现 |
| E 抠像跟踪合成 | P-02→R-01~R-04→R-05/R-06→R-10→V-06/V-10→O-03 | 绿幕角点变背景色、原绿幕区域显示背景（差<45 且不偏绿）、衣服蓝色保留、点跟踪误差<4px、跟踪标记落点、平面跟踪关键帧误差<6px、附着文字已渲染 |
| F 粒子特效 | C-01→V-02~V-05→K-01→O-03 | 非黑占比>2%、粒子随时间增多 1.3 倍、高亮彩色像素、K-01 采样起伏、运动能量 |

## 关键设计决策与实测坑（详见 [`docs/ae_notes.md`](docs/ae_notes.md)）

- **批处理而非常驻**：`-noui -r` 执行完自动退出（6~17s/次），退出码不可作失败判据，以 `result.json` 为准；任务对象内嵌为 ASCII 转义。
- **崩溃边界**：`app.newProject()`、`text.applyPreset()` 在 `-noui` 下使 AE 崩溃；`om.setSettings({"Format"})` 只读；`Shape.inTangents` getter 返回新数组导致路径顶点数不一致时 AE 挂起；`layer.moveTo(数字)` 报 `INDEXED_GROUP`。均已绕开并记入台账。
- **Keylight 1.2 在本机 `-noui` 下参数可写但渲染不生效**（实测输出与输入像素一致）→ R-01 默认直接用内置「颜色键」（效果名即 AE 中文默认名 `颜色键`）完成抠像，产物里只有一个正常命名的抠像效果；显式 `keylight=True` 才写入 Keylight 参数；流程 E 增加"绿幕区域显示背景"硬断言。
- **产物不留自动化痕迹**：默认命名全部语义化（颜色键 / 文字轮廓 / 追踪轮廓 / 空对象素材随图层名 / T-08 动画器默认中文名），表达式省略 `* 1 + 0` 恒等包装；流程 A~F 使用作品语义命名（如 `城市掠影`、`辅助粒子层`、`粒子贴图`、`副标题入场`），`tests/test_catalog.py` 有防回归断言。
- **无 H.264 模板** → `.mp4` = AE 渲染 ProRes 母版 + ffmpeg 转 H.264/AAC；**ffmpeg 在 Windows 把输出路径 `\` 当转义符** → 统一正斜杠。
- **未安装插件**（Deep Glow / VC Color Vibrance / Trapcode Particular）→ V-05/V-06/V-08 用内置等价实现并在返回值中注明 `engine` / `note`；检测到插件时优先用插件。
- **AE 原生跟踪面板不可无界面化** → R-05/R-07/R-08/R-09/R-10 的数据由 `aetrack.py` 计算后经 R-06~R-10 写入 AE 关键帧/蒙版/摄像机；M-07/M-08 由 `aemask.py` 计算轮廓后经 `R.applyContours` 写成蒙版。
- **ES3 限制**：无 `JSON/forEach/trim/Array.indexOf`；数字参数路径按 matchName 后缀匹配；`canVaryOverTime=false` 的属性不能打关键帧（CC Particle World 的 Birth Rate）。
- 完整实测误差、参数表与 21 条踩坑清单见 [`docs/ae_notes.md`](docs/ae_notes.md)。

## 开源协议

本项目以 [MIT License](LICENSE) 开源。仓库地址：<https://github.com/lian4211/ae-agent>。
