# 产物成分与"自动化痕迹"审计（out/flows/*.aep 与 out/smoke/smoke.aep）

> 审计时间：2026-12-17。方法：用本机 AE 2022（22.0x111）重新打开 7 个产物工程，通过 `INFO(details=True)` 与深度探针（遍历 `project.item / comp.layer / transform / Effect Parade / Mask Parade / Text Animators / Marker / RenderQueue`）导出结构，逐项核对"是否原生可编辑成分"与"是否有脚本生成的痕迹"。
> 原始明细：`out/inspect/analysis.txt`、`out/inspect/deep_*.json`（`out/` 不入库，可按 §6 复现）。

## 1. 结论摘要

1. **产物是完整的原生 AE 工程**：打开后项目面板有合成、素材、纯色，合成内是真实图层（文本层 / 纯色层 / 素材层 / 形状层 / 摄像机 / 灯光 / 空对象 / 调整图层），图层下是原生变换属性、关键帧、缓动、表达式、蒙版、效果与文字动画器。**不是**把成片压成单层视频或图片冒充工程；不依赖 `ae_runtime.jsx` 或任何脚本即可在 AE 里打开、编辑、重渲染。
2. **与 Animate"元件 + 图层"的对应**：AE 没有 Animate 的"元件库/实例"概念，等价物是项目面板的 **合成（可嵌套为预合成）/ 素材 / 纯色** + 合成内的 **图层**。本工具链的产物里这些成分齐全，且文字保持活文本（未转曲）、蒙版是真实 Mask Path、关键帧是真实 Keyframe（带 KeyframeEase）、效果是 AE 内置效果实例。
3. **没有隐藏标记/水印/脚本残留**：工程里没有写入工具名、标记、注释、隐藏图层或未用素材（除 AE 自动创建的"纯色"文件夹）；7 个工程 `footage_missing` 均为空，无引导层，无第三方插件缺失。
4. **但有可见的"自动化痕迹"**：集中在 3 处——① Key 层同时挂 `Keylight (1.2)` 与名为 **`内置抠像回退`** 的颜色键；② 粒子流程的 **`AuxEmitter` 第二层 CC Particle World** 与隐藏的 `tex` 层；③ 预设动画器名 **`预设 fade_up`**。另外跟踪/平面跟踪的关键帧是"Python 计算后逐帧写入"的规整数据，结构上像手动应用跟踪结果，但机制上不是 AE 原生 Tracker/Camera Tracker 的产物（无跟踪点、无 3D 点云）。`smoke.aep` 是测试工程（含禁用层、测试命名、`空 1/空 2`），不应作为作品交付。

## 2. 逐流程成分表（AE 重新打开后实测）

| 工程 | 合成 | 图层与可编辑成分 | 缺失素材 / 未用项 / 禁用层 |
| --- | --- | --- | --- |
| flow_a.aep（182KB） | `FlowA` 320×180@30 1.5s | 4 层：`Title` 文本层（"AE-Agent 基础成片"，MicrosoftYaHei-Bold 18px，填充黄 `[1,0.867,0.333]`，描边 2px 黑）；`tone` 音频层；`clip` 素材层；`bg` 纯色层 | 无 / 无 / 无 |
| flow_b.aep（156KB） | `FlowB` 320×180@30 1.5s，合成运动模糊开 | 2 层：`Dot` 纯色层（位置 4 个关键帧 `[60,90,0]→[160,50,0]→[260,120,0]→[160,90,0]`，缓动含影响量 70；旋转 2 帧 0→180°，速度 120°/s）；`clip` 素材层 | 无 / 仅"纯色"文件夹 / 无 |
| flow_c.aep（224KB） | `FlowC` 2s；`FlowC_Matte` 1.5s | `FlowC`：`clip` 带蒙版 `Iris`（椭圆，4 个路径关键帧 0/0.6/1.2/2s，羽化 5）+ `bg`；`FlowC_Matte`：`clip` 用 Alpha 轨道遮罩（`trackMatteType=5013`），遮罩源为文本层 `MatteText`（"AE" 96px 白，禁用显示） | 无 / 无 / `MatteText`（遮罩源正常做法） |
| flow_d.aep（169KB） | `FlowD` 320×180@30 2.5s，无素材（纯文本合成） | 2 层：`Main` 文本层（"AE-AGENT" 32px 黄，动画器 `Reveal`：不透明度 0 + 位置偏移 `[0,36,0]`，范围选择器"起始/结束"2 个关键帧 0→100）；`Sub` 文本层（"Motion Graphics" 16px 蓝，位置 2 个缓动关键帧；动画器 `预设 fade_up`：位置 `[0,40,0]` + 不透明度 0，选择器 2 个关键帧） | 无 / 无 / 无 |
| flow_e.aep（481KB） | `Key` 1.5s；`Track` 1s；`Planar` 0.667s | `Key`：`gs` 素材层（效果 `Keylight (1.2)` 80 项参数：Screen Colour 绿、Gain 110、Clip Black 4 / White 98、Despill 等；`内置抠像回退` ADBE Color Key 容差 42/薄化 2/羽化 4；`发光` ADBE Glo2 半径 18/强度 0.6/阈值 153；蒙版 `Inner` 椭圆羽化 20）+ `bg`（高斯模糊 3）。`Track`：`Marker` 文本层（"●" 20px 黄，位置 30 个逐帧关键帧）+ `trk`。`Planar`：`跟踪摄像机`（摄像机，位置 20 帧，z=-1200）、`跟踪平面`（空对象，位置/缩放/旋转各 20 帧）、`Badge` 文本层（"ATTACH" 14px 红，父级=`跟踪平面`）、`pl` | 无 / 仅"纯色"文件夹 / 无 |
| flow_f.aep（254KB） | `Particles` 320×180@30 2s | 3 层：`Emit`（CC Particle World：Birth Rate 0.9、Longevity 1.4、Velocity 4 个关键帧、Gravity 3 个关键帧、Resistance 0.4、Texture Layer=3、Scatter 25、Birth/Death Size 与颜色）；`AuxEmitter`（第二个 CC Particle World：Birth Rate 0.35、Longevity 1.0、Birth Size 0.08、Max Opacity 75、蓝→红）；`tex` 素材层（禁用，作为粒子贴图源） | 无 / 仅"纯色"文件夹 / `tex`（贴图源隐藏） |
| smoke.aep（591KB，**测试工程**） | `Smoke` 2s（16 层）；`ClipComp` 1.5s | 覆盖 77 项的混合测试：文本 `Txt/PathTxt/TxtCopy/TxtCopyB`、形状层 `Shape`（自动追踪 4 个蒙版 + 亮度键）、`字形轮廓层`（3 个字形蒙版）、`Ctrl` 空对象（滑块 `Amount`=60、31 个位置关键帧、`time` 表达式）、`Solid` 粒子层（`wiggle(2,12,1)`、`time*30`、pick-whip 风格引用）、`clip`（Keylight + 颜色键 + `ClipMask` 30 帧蒙版路径）、`bg`（CC Toner + 24 帧稳定关键帧）、`Adj`、`Cam`、`Light`、`TxtCopy`（禁用，V-08 测试） | 无 / `seq` 未用 / `TxtCopy`（测试用） |

说明：flow_a~f 是**按需求文档 6 条流程搭的 320×180 验收小样**，不是完整课程期末作品规格；`smoke.aep` 是 77 项操作的测试集合，不应对外当作品展示。

## 3. 与"手动制作"的相同点（可编辑性证据）

- **真实工程格式**：`.aep` 为 AE 原生二进制工程，重新打开无报错、无缺失素材（7 个工程 `footage_missing` 全为空）、无第三方插件依赖（Keylight、Color Key、Glow、Gaussian Blur、CC Particle World、CC Toner、Drop Shadow、Vibrance、Brightness & Contrast、Luma Key、Slider Control 均为 AE 内置效果）。
- **真实图层类型**：文本层（`ADBE Text Layer`）、素材层（`ADBE AV Layer`）、纯色层、形状层（`ADBE Vector Layer`）、摄像机（`ADBE Camera Layer`）、灯光（`ADBE Light Layer`）、空对象（`nullLayer=true`）、调整图层（`adjustmentLayer=true`）均出现且是原生对象。
- **可继续手改**：文本未转曲，字体/字号/填充/描边/字距都在；关键帧可拖拽、缓动曲线可继续调；蒙版路径/羽化/扩展可改；效果参数全部在效果控件面板；文字动画器（Reveal / fade_up）和范围选择器都是原生 Animator/Selector；表达式是活表达式（`enabled=true`），不是烘焙结果。
- **无隐藏内容**：没有 guideLayer、没有未用素材（除 AE 自动建的"纯色"文件夹）、没有工具签名/标记/注释、没有把成片视频塞回工程冒充。

## 4. 特殊痕迹清单

### 4.1 明显痕迹（懂 AE 的人打开工程即可发现）

| 位置 | 痕迹 | 为什么出现 | 影响 | 消除/弱化建议 |
| --- | --- | --- | --- | --- |
| flow_e `Key` 层 `gs` 的效果栈 | 同时存在 `Keylight (1.2)` 与 **`内置抠像回退`**（ADBE Color Key）两个抠像效果 | 实测 Keylight 1.2 在本机 `-noui` 下参数可写但渲染不生效，运行时默认追加颜色键完成实际抠像 | 最明显的自动化痕迹：效果名直接叫"内置抠像回退"；实际生效的是颜色键而非 Keylight | 交付工程里把回退效果改名为普通"颜色键"，或二选一（删掉未生效的 Keylight 并注明用颜色键）；若要保留 Keylight 需在 GUI 会话下渲染 |
| flow_f `AuxEmitter` 层 | 第二个纯色层挂第二个 CC Particle World，层名 `AuxEmitter`，位置 X/Y=0 | 本机无 Trapcode Particular，V-05"粒子物理/辅助系统"用第二层 CC Particle World 等价实现 | 手动用 CC Particle World 一般只加一个效果；多出的 `AuxEmitter` 层名与位置 0 明显是脚本生成 | 把该层改成语义化命名（如"辅助粒子层"）并挪到画面内合理位置；或在课程说明中明确它是"双发射器"设计 |
| flow_f `tex` 层 | 贴图源层 `tex` 被禁用（`enabled=false`） | 粒子贴图只需提供图层源，不需要显示 | 隐藏源层是常见做法，但 `tex` 这种短名像脚本命名 | 改名为"粒子贴图"并保留禁用即可，属正常做法 |
| flow_d `Sub` 的动画器 | 文本动画器名 **`预设 fade_up`** | T-08 内置预设自动命名"预设 <name>" | 一眼看出是调用预设库生成，不是手动命名的动画器 | 预设命名参数 `name` 传语义化名字（如 "副标题入场"） |
| 跟踪类关键帧 | `Track/Marker` 位置 30 个逐帧线性关键帧；`Planar/跟踪平面` 位置/缩放/旋转各 20 帧；`跟踪摄像机` 位置 20 帧（z 恒为 -1200），无目标点、无缩放/景深关键帧；`ClipMask` 蒙版路径 30 帧 | R-06/R-10/R-08 把 Python（OpenCV）算出的跟踪数据逐帧写成关键帧 | 结构上像"手动跟踪后应用"，但 AE 原生 Camera Tracker 会生成 3D 跟踪点/空对象、摄像机带目标点与景深；我们的平面跟踪是 2D 相似变换写到空对象+摄像机位置，机制不同 | 这是实现原理决定的，若作业要求"AE 摄像机跟踪"需说明或用真 Camera Tracker；否则可把关键帧精简/平滑，减少机械规整感 |
| 空对象素材名 | 项目面板素材 `空 1`（flow_e）、`空 1`/`空 2`（smoke），而图层已改名 `跟踪平面` | AE 新建空对象时自动建的 100×100 纯色素材，脚本只改了图层名 | 项目面板里仍能看到默认名 | 创建空对象时同时重命名其 source 或保持默认（手动操作也常这样） |
| 工程/图层命名 | `FlowA`~`FlowF`、`Key/Track/Planar/Particles`、`Dot/Marker/Inner/Box/Hole/ClipMask`、`Emit/AuxEmitter/tex` | 流程脚本的测试命名 | 像"测试样例"而不是作品命名 | 交付时按作品语义统一命名 |
| flow_a 标题 | 文本内容 "AE-Agent 基础成片" | 流程 A 的演示标题 | 工具名进入画面 | 改为作品标题 |

### 4.2 轻微痕迹 / 需注意但不影响可编辑性

- **绝对路径素材链接**：工程引用 `assets/...` 的绝对路径（手动工程同样如此）；把 `.aep` 拷到别的机器会缺素材，交付前应连同素材打包或使用 AE 的"收集文件"。
- **规格是验收小样**：320×180 / 1.5~2.5s，不是课程作业常见 1920×1080 成片；且 flow_a~f 是单场景小样，不含片头/多镜头/音效设计等完整作品结构。
- **渲染队列保留已渲染项**（每个工程 1~2 项）：手动导出后不清理队列也会这样，属正常。
- **表达式包装**（仅 smoke）：`(comp("Smoke").layer("Ctrl").effect("Amount")("滑块")) * 1 + 0`、`0 + 20 * Math.sin(time * 1 * Math.PI * 2 + 0)` 带 `* 1 + 0`、`0 +` 的模板式写法，是生成器痕迹；flow A~F 中无表达式。
- **预设/蒙版命名**（仅 smoke）：`预设 typewriter`、`字形 1/2/3`、`自动追踪 1~4`、`文本路径`、`Amount` 滑块——测试工程无需处理，不对外展示即可。
- **不保存撤销历史**：AE 工程本身不存 undo 栈，打开后与手动保存的工程一致。

### 4.3 干净之处（没有的痕迹）

- 没有脚本插件/CEP 扩展依赖；`.aep` 脱离本工具链可直接用 AE 打开。
- 没有写入任何自定义 metadata、标记（comp/layer markers 全空）、注释、隐藏水印。
- 没有未用素材（flow 工程仅 AE 自动生成的"纯色"文件夹为空）。
- 没有把关键帧/文字/蒙版烘焙成不可编辑的位图或视频。
- 产物不包含任何 `ae_runtime.jsx` 或任务脚本的残留文件。

## 5. 如果要作为课程作品交付

1. **另写一个正式构建脚本**（用同一套 `ae.AE` API）：1920×1080 / 30fps / 10~30s、多合成（片头/主体/片尾/预合成）、规范命名（中文语义化），而不是直接交 `flows_ae.py` 的 320×180 验收小样；`smoke.aep` 不要交。
2. **清理痕迹**：Key 层把回退颜色键改名为普通"颜色键"并删掉未生效的 Keylight（或改用 GUI 渲染）；`AuxEmitter`、`tex`、`预设 fade_up` 改名/设置 `name`；重命名空对象素材；flow A 标题换作品名。
3. **打包素材**：使用 AE 菜单"文件 → 依赖项 → 收集文件"或自行整理素材目录，避免绝对路径。
4. **导出成片**：`a.render(comp, "out/final.mp4", template="high_quality")` 会输出 H.264/AAC 并自动 ffprobe 校验；同时保留 `.aep` 作为"可编辑工程"交付物。

## 6. 复现审计

```bash
python scripts/audit_projects.py    # 用 AE 重新打开 7 个工程，深度导出到 out/inspect/deep_*.json（约 45 秒）
```

> 说明：`scripts/audit_projects.py` 的探针 JSX 放在无空格临时目录（`AfterFX.exe -r` 对含空格路径会静默失败）；`out/inspect/analysis.txt` 为据此整理的逐层明细，可按 `docs/ae_notes.md` 的字段说明复现。
