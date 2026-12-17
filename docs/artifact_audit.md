# 产物成分与"自动化痕迹"审计（out/flows/*.aep 与 out/smoke/smoke.aep）

> 审计时间：2026-12-17（第二轮：清理痕迹后重新生成产物并复核）。方法：用本机 AE 2022（22.0x111）重新打开 7 个产物工程，通过 `INFO(details=True)` 与深度探针（遍历 `project.item / comp.layer / transform / Effect Parade / Mask Parade / Text Animators / Marker / RenderQueue`）导出结构，逐项核对"是否原生可编辑成分"与"是否有脚本生成的痕迹"。
> 原始明细：`out/inspect/deep_*.json`、`out/inspect/analysis2.txt`（`out/` 不入库，可按 §6 复现）。
> 首轮审计列出的痕迹已在 §7 中全部清理并复核。

## 1. 结论摘要

1. **产物是完整的原生 AE 工程**：打开后项目面板有合成、素材、纯色，合成内是真实图层（文本层 / 纯色层 / 素材层 / 形状层 / 摄像机 / 灯光 / 空对象 / 调整图层），图层下是原生变换属性、关键帧、缓动、表达式、蒙版、效果与文字动画器。**不是**把成片压成单层视频或图片冒充工程；不依赖 `ae_runtime.jsx` 或任何脚本即可在 AE 里打开、编辑、重渲染。
2. **与 Animate"元件 + 图层"的对应**：AE 没有 Animate 的"元件库/实例"概念，等价物是项目面板的 **合成（可嵌套为预合成）/ 素材 / 纯色** + 合成内的 **图层**。本工具链的产物里这些成分齐全，且文字保持活文本（未转曲）、蒙版是真实 Mask Path、关键帧是真实 Keyframe（带 KeyframeEase）、效果是 AE 内置效果实例。
3. **没有隐藏标记/水印/脚本残留**：工程里没有写入工具名、标记、注释、隐藏图层或未用素材（除 AE 自动创建的"纯色"文件夹）；7 个工程 `footage_missing` 均为空，无引导层，无第三方插件缺失。
4. **首轮审计列出的可见"自动化痕迹"已全部消除（§7）**：`Key` 层只剩一个名为 `颜色键` 的抠像效果（不再有 Keylight + 回退双效果）；粒子流程为 `主粒子发射` / `辅助粒子层` / `粒子贴图`；文字动画器为 `逐字显现` / `副标题入场`；空对象底层素材随图层名（`跟踪平面` / `Ctrl`）；工程/合成/图层/蒙版统一为作品语义命名；表达式不再带 `* 1 + 0` 恒等包装。仍属"实现原理决定"的一点是跟踪关键帧由 Python 计算后逐帧写入（结构上像手动应用跟踪结果，但不是 AE 原生 Tracker 的 3D 点云），见 §4.2。`smoke.aep` 是测试工程（含禁用层、测试命名），不应作为作品交付。

## 2. 逐流程成分表（清理后，AE 重新打开实测）

| 工程 | 合成 | 图层与可编辑成分 | 缺失素材 / 未用项 / 禁用层 |
| --- | --- | --- | --- |
| flow_a.aep（177KB） | `城市掠影` 320×180@30 1.5s | 4 层：`主标题` 文本层（"城市掠影"，MicrosoftYaHei-Bold 18px，填充黄 `[1,0.867,0.333]`，描边 2px 黑）；`配乐` 音频层；`主画面` 素材层（不透明度 80）；`背景底图` 素材层 | 无 / 无 / 无 |
| flow_b.aep（152KB） | `圆点轨迹` 320×180@30 1.5s，合成运动模糊开 | 2 层：`橙色圆点` 纯色层（位置 4 个关键帧 `[60,90,0]→[160,50,0]→[260,120,0]→[160,90,0]`，缓动含影响量 70；旋转 2 帧 0→180°，速度 120°/s）；`主画面` 素材层（不透明度 45） | 无 / 仅"纯色"文件夹 / 无 |
| flow_c.aep（219KB） | `光圈转场` 2s；`文字遮罩` 1.5s | `光圈转场`：`主画面` 带蒙版 `光圈`（椭圆，4 个路径关键帧 0/0.6/1.2/2s，羽化 5）+ `背景底图`；`文字遮罩`：`主画面` 用 Alpha 轨道遮罩（`trackMatteType=5013`），遮罩源为文本层 `遮罩文字`（"AE" 96px 白，禁用显示） | 无 / 无 / `遮罩文字`（遮罩源正常做法） |
| flow_d.aep（165KB） | `标题演绎` 320×180@30 2.5s，无素材（纯文本合成） | 2 层：`主标题` 文本层（"MOTION" 32px 黄，动画器 `逐字显现`：不透明度 0 + 位置偏移 `[0,36,0]`，范围选择器"起始/结束"2 个关键帧 0→100）；`副标题` 文本层（"动态图形设计" 16px 蓝，位置 2 个缓动关键帧；动画器 `副标题入场`：位置 `[0,40,0]` + 不透明度 0，选择器 2 个关键帧） | 无 / 无 / 无 |
| flow_e.aep（414KB） | `绿幕合成` 1.5s；`点跟踪` 1s；`平面跟踪` 0.667s | `绿幕合成`：`绿幕人物` 素材层（效果 `颜色键` ADBE Color Key：主色绿、容差 42 / 薄化边缘 2 / 羽化边缘 4；`发光` ADBE Glo2 半径 18/强度 0.6/阈值 153；蒙版 `主体范围` 椭圆羽化 20）+ `背景底图`（高斯模糊 3）。`点跟踪`：`跟踪标记` 文本层（"●" 20px 黄，位置 30 个逐帧关键帧）+ `跟踪底图`。`平面跟踪`：`跟踪摄像机`（摄像机，位置 20 帧，z=-1200）、`跟踪平面`（空对象，底层素材已改名 `跟踪平面`；位置/缩放/旋转各 20 帧）、`附着标签` 文本层（"ATTACH" 14px 红，父级=`跟踪平面`）、`平面底图` | 无 / 仅"纯色"文件夹 / 无 |
| flow_f.aep（249KB） | `粒子星尘` 320×180@30 2s | 3 层：`主粒子发射`（CC Particle World：Birth Rate 3.0、Longevity 1.4、Producer Position 0.5/0.45、Velocity 4 个关键帧、Gravity 3 个关键帧、Resistance 0.4、Texture Layer=3、Scatter 25、Birth/Death Size 与颜色）；`辅助粒子层`（第二个 CC Particle World：Birth Rate 1.8、Longevity 1.0、Producer Position 0.5/0.55、Birth/Death Size 0.12/0.05、蓝→红）；`粒子贴图` 素材层（禁用，作为粒子贴图源） | 无 / 仅"纯色"文件夹 / `粒子贴图`（贴图源隐藏，正常做法） |
| smoke.aep（523KB，**测试工程**） | `Smoke` 2s（16 层）；`ClipComp` 1.5s | 覆盖 77 项的混合测试：文本 `Txt/PathTxt/TxtCopy/TxtCopyB`、形状层 `Shape`（`追踪轮廓 1~4` 蒙版 + 亮度键）、`文字轮廓层`（`文字轮廓 1/2/3` 蒙版）、`Ctrl` 空对象（滑块 `Amount`=60、31 个位置关键帧、`20 * Math.sin(time * Math.PI * 2)`）、`Solid` 粒子层（`wiggle(2, 12, 1)`、`time * 30`、pick-whip 引用 `(…position) * 0.5`）、`辅助粒子层`、`clip`（`颜色键` + `ClipMask` 30 帧蒙版路径）、`bg`（CC Toner + 24 帧稳定关键帧）、`Adj`、`Cam`、`Light`、`TxtCopy`（禁用，V-08 测试） | 无 / `seq` 未用 / `TxtCopy`（测试用） |

说明：flow_a~f 是**按需求文档 6 条流程搭的 320×180 验收小样**，不是完整课程期末作品规格；`smoke.aep` 是 77 项操作的测试集合，不应对外当作品展示。

## 3. 与"手动制作"的相同点（可编辑性证据）

- **真实工程格式**：`.aep` 为 AE 原生二进制工程，重新打开无报错、无缺失素材（7 个工程 `footage_missing` 全为空）、无第三方插件依赖（Color Key、Glow、Gaussian Blur、CC Particle World、CC Toner、Drop Shadow、Vibrance、Brightness & Contrast、Luma Key、Slider Control 均为 AE 内置效果）。
- **真实图层类型**：文本层（`ADBE Text Layer`）、素材层（`ADBE AV Layer`）、纯色层、形状层（`ADBE Vector Layer`）、摄像机（`ADBE Camera Layer`）、灯光（`ADBE Light Layer`）、空对象（`nullLayer=true`）、调整图层（`adjustmentLayer=true`）均出现且是原生对象。
- **可继续手改**：文本未转曲，字体/字号/填充/描边/字距都在；关键帧可拖拽、缓动曲线可继续调；蒙版路径/羽化/扩展可改；效果参数全部在效果控件面板；文字动画器（`逐字显现` / `副标题入场`）和范围选择器都是原生 Animator/Selector；表达式是活表达式（`enabled=true`），不是烘焙结果。
- **无隐藏内容**：没有 guideLayer、没有未用素材（除 AE 自动建的"纯色"文件夹）、没有工具签名/标记/注释、没有把成片视频塞回工程冒充。

## 4. 痕迹清单（清理后状态）

### 4.1 原"明显痕迹"处理结果（详见 §7）

| 位置 | 首轮发现的痕迹 | 现状（第二轮复核） |
| --- | --- | --- |
| flow_e `绿幕合成` 的 `绿幕人物` 效果栈 | 同时挂 `Keylight (1.2)` 与 `内置抠像回退`（ADBE Color Key） | ✅ **已消除**：只剩一个名为 `颜色键` 的 ADBE Color Key（主色绿/容差 42/薄化 2/羽化 4）+ `发光`；不再有 Keylight 与"回退"命名 |
| flow_f `辅助粒子层` 层 | 第二层 CC Particle World 命名 `AuxEmitter`，Producer Position 为 (0,0) 从角落发射 | ✅ **已消除**：层/素材名 `辅助粒子层`，Producer Position 0.5/0.55，Birth/Death Size 0.12/0.05，与主发射器构成合理的双发射器设计 |
| flow_f `粒子贴图` 层 | 贴图源层命名 `tex` 被禁用 | ✅ **已消除**：改名 `粒子贴图` 并保留禁用（贴图源隐藏属正常做法） |
| flow_d `副标题` 的动画器 | 动画器名 `预设 fade_up` | ✅ **已消除**：动画器名 `副标题入场`（T-08 默认名也改为语义化中文，见 §7） |
| 空对象素材名 | 项目面板素材 `空 1`（flow_e）、`空 1`/`空 2`（smoke），图层已改名 `跟踪平面` | ✅ **已消除**：创建/命名空对象时同步重命名底层纯色素材（flow_e 为 `跟踪平面`，smoke 为 `Ctrl`/`跟踪平面`） |
| 工程/图层命名 | `FlowA~F`、`Key/Track/Planar/Particles`、`Dot/Marker/Inner/Box/Hole/ClipMask`、`Emit/AuxEmitter/tex` | ✅ **已消除（flow A~F）**：改为 `城市掠影`、`圆点轨迹`、`光圈转场/文字遮罩`、`标题演绎`、`绿幕合成/点跟踪/平面跟踪`、`粒子星尘` 等作品语义命名；`smoke.aep` 仍是测试工程命名 |
| flow_a 标题 | 文本内容 "AE-Agent 基础成片" | ✅ **已消除**：改为作品标题 "城市掠影" |
| 跟踪类关键帧 | `Track/Marker` 位置 30 个逐帧线性关键帧；`Planar/跟踪平面` 位置/缩放/旋转各 20 帧；`跟踪摄像机` 位置 20 帧（z 恒 -1200），无目标点、无缩放/景深关键帧；`ClipMask` 蒙版路径 30 帧 | ⚠️ **保留（实现原理决定）**：R-06/R-10/R-08 把 Python（OpenCV）算出的跟踪数据逐帧写成关键帧。结构上像"手动跟踪后应用"，但 AE 原生 Camera Tracker 会生成 3D 跟踪点/空对象、摄像机带目标点与景深；本工具链的平面跟踪是 2D 相似变换写到空对象+摄像机位置。若作业要求"AE 摄像机跟踪"需说明，否则可进一步精简/平滑关键帧 |

### 4.2 轻微痕迹 / 需注意但不影响可编辑性

- **绝对路径素材链接**：工程引用 `assets/...` 的绝对路径（手动工程同样如此）；把 `.aep` 拷到别的机器会缺素材，交付前应连同素材打包或使用 AE 的"收集文件"。
- **规格是验收小样**：320×180 / 1.5~2.5s，不是课程作业常见 1920×1080 成片；且 flow_a~f 是单场景小样，不含片头/多镜头/音效设计等完整作品结构。
- **渲染队列保留已渲染项**（每个工程 1~2 项）：手动导出后不清理队列也会这样，属正常。
- **表达式写法（仅 smoke）**：`comp("Smoke").layer("Ctrl").effect("Amount")("滑块")`、`20 * Math.sin(time * Math.PI * 2)`、`wiggle(2, 12, 1)`、`seedRandom(3, true); Math.round(random(40, 100))` —— 已去掉 `* 1 + 0`、`0 +`、`(…)` 等恒等包装，与手动写法一致。flow A~F 中无表达式。
- **测试工程命名（仅 smoke）**：`Txt/PathTxt/Anim1/Box/Hole/ClipMask` 等是 77 项操作的测试集合，不对外展示即可（但默认生成名已语义化：`颜色键`、`文字轮廓 N`、`追踪轮廓 N`、`打字机`、`辅助粒子层`、空对象素材 `Ctrl`/`跟踪平面`）。
- **不保存撤销历史**：AE 工程本身不存 undo 栈，打开后与手动保存的工程一致。

### 4.3 干净之处（没有的痕迹）

- 没有脚本插件/CEP 扩展依赖；`.aep` 脱离本工具链可直接用 AE 打开。
- 没有写入任何自定义 metadata、标记（comp/layer markers 全空）、注释、隐藏水印。
- 没有未用素材（flow 工程仅 AE 自动生成的"纯色"文件夹为空）。
- 没有把关键帧/文字/蒙版烘焙成不可编辑的位图或视频。
- 产物不包含任何 `ae_runtime.jsx` 或任务脚本的残留文件。

## 5. 如果要作为课程作品交付

1. **另写一个正式构建脚本**（用同一套 `ae.AE` API）：1920×1080 / 30fps / 10~30s、多合成（片头/主体/片尾/预合成）、规范命名（中文语义化），而不是直接交 `flows_ae.py` 的 320×180 验收小样；`smoke.aep` 不要交。
2. **痕迹清理已内置**（§7）：运行时默认只挂 `颜色键`、空对象素材随图层名、T-08 动画器默认中文语义名、M-07/M-08 默认前缀 `文字轮廓`/`追踪轮廓`、表达式无恒等包装；`flows_ae.py` 已按作品语义命名并作为写法参考。
3. **打包素材**：使用 AE 菜单"文件 → 依赖项 → 收集文件"或自行整理素材目录，避免绝对路径。
4. **导出成片**：`a.render(comp, "out/final.mp4", template="high_quality")` 会输出 H.264/AAC 并自动 ffprobe 校验；同时保留 `.aep` 作为"可编辑工程"交付物。

## 6. 复现审计

```bash
python scripts/audit_projects.py    # 用 AE 重新打开 7 个工程，深度导出到 out/inspect/deep_*.json（约 40 秒）
```

> 说明：`scripts/audit_projects.py` 的探针 JSX 放在无空格临时目录（`AfterFX.exe -r` 对含空格路径会静默失败）；逐层明细可由 `out/inspect/deep_*.json` 生成（`out/inspect/analysis2.txt` 为第二轮复核明细）。

## 7. 痕迹清理记录（2026-12-17 第二轮）

| # | 首轮痕迹 | 清理位置 | 改动 | 复核结果（deep_*.json） |
| --- | --- | --- | --- | --- |
| 1 | `内置抠像回退` + Keylight 双效果 | `ae_runtime.jsx` R-01~R-04 | R-01 默认只添加 `ADBE Color Key`，效果名 `颜色键`；显式 `keylight=True` / `fallback=False` 才写 Keylight 1.2 参数；R-02 同步颜色键参数；R-03/R-04 在无 Keylight 时不新建 Keylight 而返回说明 | flow_e `绿幕人物` fx = `[('颜色键','ADBE Color Key'), ('发光','ADBE Glo2')]`；像素断言（绿幕变背景、主体保留）仍通过 |
| 2 | `AuxEmitter` 层、Producer Position (0,0) | `ae_runtime.jsx`（V-05 默认 `辅助粒子`）+ `flows_ae.py` flow_f | aux 命名 `辅助粒子层`，显式给 `position_x=0.5, position_y=0.55, birth_size=0.12, death_size=0.05, gravity=0.18`；主发射器 Birth Rate 3.0 保证非黑占比断言 | flow_f 层/素材 `主粒子发射`/`辅助粒子层`/`粒子贴图`；F 流程 6 项断言全过 |
| 3 | `tex` 贴图源层 | `flows_ae.py` flow_f | 改名 `粒子贴图`，保持禁用 | 素材/图层 `粒子贴图`，`enabled=False` |
| 4 | `预设 fade_up` 动画器 | `ae_runtime.jsx` T-08 + `flows_ae.py` flow_d | T-08 新增 `PRESET_ANIM_NAMES` 语义化默认名（淡入/打字机/向上淡入…）；flow_d 传 `name="副标题入场"`，主标题动画器 `逐字显现` | flow_d animators = `['副标题入场']`、`['逐字显现']`；smoke T-08 = `打字机` |
| 5 | 空对象素材 `空 1`/`空 2` | `ae_runtime.jsx` L-01 null 分支 + R-10 | 创建/改名空对象后同步 `layer.source.name = layer.name` | flow_e 素材 `跟踪平面`；smoke 素材 `Ctrl`/`跟踪平面`，无 `空 N` |
| 6 | 测试代号命名 | `flows_ae.py` 全流程 + `smoke_ae.py` | 工程/合成/图层/蒙版/动画器全部改为作品语义名（见 §2 表）；smoke 的 `字形轮廓层`→`文字轮廓层`、`AuxSmoke`→`辅助粒子层` | 7 个工程项目面板与图层树复核见 `out/inspect/analysis2.txt` |
| 7 | 标题 "AE-Agent 基础成片" | `flows_ae.py` flow_a | 改为 "城市掠影" | flow_a 文本 = `城市掠影` |
| 8 | 表达式 `* 1 + 0` / `0 +` / `(…)` 模板 | `ae_runtime.jsx` E-02/E-05/E-06/E-07 | 新增 `exprWave / exprLinearTerm / exprScaleOffset` 辅助，省略恒等项；如 `time`、`20 * Math.sin(time * Math.PI * 2)`、`index`、`index * 10`、纯控制器引用 | smoke 表达式复核：`time * 30`、`wiggle(2, 12, 1)`、`20 * Math.sin(time * Math.PI * 2)`、`(comp("Smoke").layer("Ctrl").transform.position) * 0.5`、`comp("Smoke").layer("Ctrl").effect("Amount")("滑块")`、`seedRandom(3, true); Math.round(random(40, 100))` |
| 9 | 默认前缀 `字形` / `自动追踪` | `ae_runtime.jsx` M-07/M-08 | 默认前缀改为 `文字轮廓` / `追踪轮廓`（仍可用 `prefix` 覆盖） | smoke：`文字轮廓 1/2/3`、`追踪轮廓 1~4` |
| 10 | 防回归 | `tests/test_catalog.py`、`tests/test_ae_api.py` | 新增断言：运行时不含旧痕迹字符串与恒等表达式模板；流程脚本不含测试代号；R-01 新参数透传 | `pytest tests -q` → 63 passed |

**清理后全量实跑**：`smoke_ae.py` 77/77 `ok=true`（89.2s）；`flows_ae.py` A~F 全部 `ok=true`（A 35.9s / B 32.9s / C 41.6s / D 37.2s / E 78.6s / F 36.3s，总 4m22s）；`scripts/audit_projects.py` 7 个工程全部重新打开成功。
