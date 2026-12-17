# GitHub 现有 After Effects 自动化项目对比（能力与原理）

> 调研时间：2026-12-17。数据来源：GitHub 仓库搜索（`gh search repos`）、各项目 README 与仓库文件树、GitHub API 元数据（星标/语言/许可证/最近推送）。
> 星标与 README 描述会随时间变化；表中"能力"以 README 自述与仓库结构为依据，未逐项目实机复现。

## 1. 调研范围

按三类检索并筛选代表项目（按星标与相关性）：

- **MCP / AI 操控 AE**：`after effects mcp` 共 20+ 仓库，取星标最高与架构有代表性的 8 个；
- **渲染 / 数据驱动自动化**：`nexrender`、`aerender` 封装、`after-effects-automation`；
- **ExtendScript 库 / Python 生成脚本**：`aequery`、`after-effects-python`。

| 项目 | ★ | 语言 | 许可证 | 最近推送 | 架构一句话 |
| --- | ---: | --- | --- | --- | --- |
| [inlife/nexrender](https://github.com/inlife/nexrender) | 1867 | JS | MIT | 2026-11-30 | 基于 `aerender` 的数据驱动渲染编排（任务/资产替换/动作插件/渲染农场/HTTP API） |
| [Dakkshin/after-effects-mcp](https://github.com/Dakkshin/after-effects-mcp) | 1037 | JS/TS | MIT | 2026-04-01 | MCP + AE ScriptUI 面板轮询命令文件；约 14 个工具 + `run-script` |
| [JUNKDOGE-JOE/after-effects-mcp](https://github.com/JUNKDOGE-JOE/after-effects-mcp) | 115 | JS | MIT | 2026-12-16 | CEP 面板内 Node MCP host（HTTP 127.0.0.1:11488）+ 原生 AEGP；16 工具、多实例、检查点恢复、预览、工具库 |
| [jhd3197/after-effects-automation](https://github.com/jhd3197/after-effects-automation) | 66 | Python | NOASSERTION | 2026-03-15 | JSON 配置 → 视频（10 种动作 + 批量变体 + CEP 聊天面板 + 模板） |
| [Engine-Room-Games/after-effects-mcp](https://github.com/Engine-Room-Games/after-effects-mcp) | 64 | JS | MIT | 2026-12-15 | 实时会话 MCP：读 comp → 改工程（关键帧/效果可编辑）→ 截图自检 → 后台渲染 |
| [ishu86/after-effects-mcp](https://github.com/ishu86/after-effects-mcp) | 62 | TS | MIT | 2026-12-13 | 70+ MCP 工具；CEP 隐藏监听器 + 文件通信；弹簧预设/表达式模板/效果模板/MG 模板 |
| [HeroicSwan/after-effects-mcp](https://github.com/HeroicSwan/after-effects-mcp) | 49 | TS | MIT | 2026-07-20 | 无面板启动桥（`AfterFX.exe -r ensure`）+ 轮询器看门狗；同步 RPC；截帧、剪辑规划、多帧 QA、导出预设 |
| [devtud/aerender](https://github.com/devtud/aerender) | 40 | Python | 无 | 2019-09-18 | `aerender` CLI 的 Python asyncio 封装 |
| [a-y-ibrahim/after-effects-mcp](https://github.com/a-y-ibrahim/after-effects-mcp) | 37 | JS | MIT | 2026-11-14 | Dakkshin 增强版：57 工具、matchName 语言无关、`see-frame`、`aerender` 后台渲染、每命令撤销组 |
| [docsforadobe/aequery](https://github.com/docsforadobe/aequery) | 54 | JS | MIT | 2025-06-06 | ExtendScript 查询/操作 DSL 库（非自动化运行器） |
| [Kalbra/after-effects-python](https://github.com/Kalbra/after-effects-python) | 12 | Python | MIT | 2021-01-29 | 用 Python 写 AE 脚本（生成 JSX） |
| [VolksRat71/after-effects-mcp-vision](https://github.com/VolksRat71/after-effects-mcp-vision) | 9 | JS | MIT | 2026-11-22 | CEP + Streamable HTTP MCP（Bearer token）；按 `Layer.id` 寻址；捕获画面自检；AE + Illustrator |
| [23d1/after-effects-mcp](https://github.com/23d1/after-effects-mcp) | 7 | TS | MIT | 2026-09-15 | 无面板：每次调用生成 JSX → `AfterFX.exe -r`（Win）/ `osascript`（mac）→ 轮询 result.json；类型化工具 + `ae_run_script` |
| **本仓库 ae-agent** | —（本地） | Python + JSX | — | 2026-12-17 | 无界面批处理 `AfterFX.exe -noui -r`：Python 声明式 77 项操作目录 + 结构化 result.json + 机器验证闭环 |

## 2. 原理对比：五类架构

AE 没有官方网络 API，唯一可编程面是 ExtendScript（ES3）；AE 自身也不提供监听端口。因此所有项目都必须自己造一条"外部进程 ↔ AE 脚本"的桥。GitHub 上实际存在五种做法：

| 架构 | 代表项目 | 桥的实现 | 优点 | 代价 / 局限 |
| --- | --- | --- | --- | --- |
| **A. 常驻面板轮询文件** | Dakkshin、ishu86、a-y-ibrahim | AE 内 ScriptUI/CEP 面板定时器轮询命令文件 → `evalFile` → 写结果文件；MCP 服务（Node）读写同一目录 | 面向已打开的工程，实时看到变化；实现简单、跨平台 | 必须装面板并保持打开；依赖轮询延迟；通常单实例；必须开启"允许脚本写文件"偏好；AE 崩溃/面板关闭即失联 |
| **B. CEP 面板内 MCP host / 原生扩展** | JUNKDOGE-JOE、VolksRat71 | CEP 面板内 Node 直接跑 MCP HTTP 服务；AEGP 原生插件补 ExtendScript 拿不到的信息（精确时间/对象定位）；多实例各自注册端点 | 低延迟、可多实例路由、可做检查点恢复/工具库/截图/权限 token | 工程量大（CEP + 原生插件 + 安装器/ZXP）；平台与 AE 版本耦合（AE 26.x 实测）；安装门槛最高 |
| **C. 无面板实时会话（per-call JSX）** | 23d1、HeroicSwan、Engine-Room-Games | MCP 服务对已运行的 AE 每次调用下发一份 JSX（Win：`AfterFX.exe -r`；mac：`osascript DoScriptFile`），轮询结果文件；HeroicSwan 用 `ensure` 脚本 + 心跳看门狗保活 | 不用装面板/扩展；类型化工具 + `run_script` 逃生口；截帧给模型看实现自检 | 要求 AE 已启动且开着工程；Windows `AfterFX.exe -r` **在脚本结束前就返回**（23d1 实测 376ms vs 脚本 1952ms），必须轮询结果文件；每次调用冷启动/排队 |
| **D. `aerender` 渲染编排** | nexrender、devtud/aerender、jhd3197 | 不操控 GUI：`aerender` CLI 渲染 + 临时目录替换工程资产（JSON 数据驱动）+ 动作插件（copy/encode/handbrake…）+ 任务库/HTTP API/渲染农场 | 适合模板化批量出片与云渲染；稳定、可并行；nexrender 明确"从不启动 AE GUI" | 只解决"渲染 + 模板变量替换"，**不构建工程内容**（层/关键帧/蒙版/表达式需预先做在模板里）；不能做 77 项操作的交互式构建 |
| **E. 无界面一次性批处理（本仓库 ae-agent）** | ae-agent | `AfterFX.exe -noui -r task.jsx`：一份任务打包多条 op，AE 执行完自动退出；桥等待进程退出后读 `result.json` | 不需要面板/扩展/常驻会话；每次批处理从干净状态开始，可脚本化、可 CI；一次启动执行整条流程（6~17s/次）；每 op 结构化结果 + undoGroup 隔离 | 冷启动开销（6~17s/次）；无实时交互；`-noui` 与 GUI 行为有差异（见 §5：Keylight 渲染不生效、`app.newProject()`/`applyPreset` 崩溃）；当前仅 Windows |

**共同点**：都绕不开 ExtendScript；都提供"执行任意脚本"逃生口（`run-script` / `ae_exec` / `ae_run_script` / `execute-script`），因为类型化工具不可能覆盖 AE 全部功能。
**本仓库的取舍**：不做"让模型自由写 JSX"，而是把需求文档 77 项固化成有契约的操作（`R.OPS["P-01".."O-04"]`），每条 op 独立 undoGroup、独立错误、独立结构化 data；任意 JSX 只作为底层机制存在，不暴露为默认路径。

## 3. 能力矩阵（按需求文档 10 组 + 验收维度）

图例：✓ 有专门工具/覆盖完整；◐ 部分覆盖或需靠 `run_script` 逃生口；— 未提供。

| 能力 | A 面板轮询（Dakkshin / ishu86 / a-y-ibrahim） | B CEP MCP host（JUNKDOGE / VolksRat71） | C 无面板实时（23d1 / HeroicSwan / Engine-Room） | D aerender 编排（nexrender / jhd3197） | E **ae-agent** |
| --- | --- | --- | --- | --- | --- |
| 2.1 项目与素材（6） | ✓ 建/开/存/导入/替换/整理 | ✓ | ✓ | ◐ 资产替换/收集，不建工程 | ✓ 6/6（序列导入、解释素材、文件夹整理） |
| 2.2 合成与时间线（6） | ✓ | ✓ | ✓ | — | ✓ 6/6（工作区、预览控制/显示） |
| 2.3 图层（8） | ✓ 文本/形状/纯色/空对象/摄像机/调整层/遮罩基础 | ✓ | ✓ | — | ✓ 8/8（另含灯光、时间属性、开关、父子、拆分） |
| 2.4 关键帧动画（9） | ◐ 设关键帧、easy ease（ishu86 另有时间缓动/偏移/反转） | ✓ | ◐ 设/删关键帧 + 脚本逃生口 | — | ✓ 9/9（影响量曲线、动态草图、路径平滑、自动定向、运动模糊、导航） |
| 2.5 蒙版遮罩（9） | ◐ 创建/修改蒙版（羽化/扩展/不透明度）、轨道遮罩 | ◐ 蒙版工具 | ◐ `run_script` | — | ✓ 9/9（路径动画、多蒙版混合、文字轮廓、自动追踪、蒙版转属性） |
| 2.6 文字（8） | ◐ 建文本 + 文本动画模板（ishu86） | ✓ | ◐ `set_text` + 脚本 | — | ✓ 8/8（路径文字、Animator+范围选择器、12 个内置预设） |
| 2.7 表达式（7） | ✓ 设/删 + 20+ 表达式模板（ishu86） | ✓ | ✓ | ◐ 模板里用表达式做个性化 | ✓ 7/7（Pick Whip、wiggle/random/time/index、滑块控制器） |
| 2.8 抠像与跟踪（10） | — | — | — | — | ✓ 10/10（颜色键默认抠像+Keylight 参数、内外遮罩、点/光流/稳定/蒙版/人脸/平面跟踪） |
| 2.9 特效与插件（10） | ◐ 增删改查/重排/复制 + 效果模板；无粒子/Deep Glow/CC Toner/亮度键 | ✓ 通用效果 | ◐ 搜索/应用/列参数/删除 | — | ✓ 10/10（粒子发射/外观/贴图/物理、Deep Glow/Vibrance 内置等价、CC Toner、亮度键、常用效果快捷） |
| 2.10 渲染导出（4） | ◐ a-y-ibrahim 支持 `aerender` 后台渲染；ishu86 未见渲染工具 | ✓ 渲染（需在 undo 组外） | ✓ `ae_render`/导出预设/多帧 QA | ✓✓ 核心能力：队列/农场/HTTP API/动作插件 | ✓ 4/4（渲染队列、输出模块模板、ProRes 母版+ffmpeg 转 H.264、ffprobe 校验） |
| **结构化观测** | ◐ MCP 文本/JSON 返回；a-y-ibrahim 每命令 ID 防串结果 | ✓ 检查点/恢复 ID、任务读取 | ✓ 同步 RPC、超时与明确错误 | ✓ 任务状态/HTTP API | ✓ 每 op `{op, ok, data\|error, line, ms}` + 任务级 `result.json`（版本/工程/耗时） |
| **可回退性** | ◐ 每命令一个 undo 组（a-y-ibrahim） | ✓ undo 修复 + 检查点/恢复 | ◐ 每工具 undo 组（23d1） | ◐ 工程副本/重跑 | ✓ 每 op 独立 undoGroup、失败不中断后续 op、不默认删除、破坏性操作需显式参数 |
| **验证闭环** | ◐ 截帧/`see-frame` 供模型看 | ✓ 预览帧 + 多帧对比 + 校验表达式 | ✓ 截帧返回图片给模型自检、多帧 QA | ◐ 渲染产物存在性/编码插件 | ✓ **程序化断言**：ffprobe + 抽帧像素/SSIM/质心/运动能量 + 跟踪真值误差；77 项冒烟 77/77、6 条流程全过、63 项纯 Python 单测 |
| **交互形态** | 实时会话（AE 打开 + 面板） | 实时会话（CEP + 原生） | 实时会话（AE 常驻） | 批处理渲染任务 | 无界面批处理（每次 6~17s，一条流程 30~85s） |
| **部署门槛** | 装面板/扩展 + 开偏好 | 安装器/ZXP + AE 版本耦合 | 装桥脚本 + AE 常驻 + 开偏好 | 装 Node/aerender + 模板工程 | 只需 `AfterFX.exe`（`AE_EXE`）；无需面板/扩展；当前仅 Windows |
| **生态规模** | ★1037 / ★62 / ★37 | ★115 / ★9 | ★7 / ★49 / ★64 | ★1867 / ★40 / ★66 | 本地课程/工程工具链 |

## 4. 关键差异：为什么 GitHub 项目几乎没有 2.8 抠像与跟踪

- **ExtendScript 没有跟踪 API**：AE 自带的点跟踪、稳定、蒙版跟踪、摄像机跟踪、Mocha 都在 UI/插件层，`app.project` 对象模型里没有"运行跟踪器"的接口。MCP 项目只能提供 `run_script` 逃生口，或让用户手动跟踪后由工具读取结果。
- **Keylight 参数可写 ≠ 可验证**：本仓库实测 Keylight 1.2 在 `-noui` 下参数读写正常但渲染输出与输入完全一致（见 `docs/ae_notes.md` §2），因此 R-01 默认改用内置颜色键完成实际抠像，并增加"绿幕区域变背景色"的像素断言。MCP 项目面向交互会话，通常不做渲染后像素级验证，这类问题不会被暴露。
- **本仓库的解法是"把计算移到 Python 侧"**：`aetrack.py` 用 OpenCV 完成点跟踪（模板匹配）、光流、稳定（特征+RANSAC 相似变换）、蒙版跟踪、人脸检测（Haar+插值）、平面跟踪（ORB+RANSAC），输出与真值对比误差 0.6~1.5px；再经 R-06~R-10 写成 AE 原生关键帧/蒙版/摄像机。`aemask.py` 用 fontTools 取字形轮廓、OpenCV 取自动追踪轮廓，经 M-07/M-08 写成 AE 蒙版。AE 仍然是"执行与渲染环境"，Python 负责 AE 不擅长或无法无界面化的计算。

## 5. 值得借鉴的设计（按项目）

| 来源 | 做法 | 对 ae-agent 的启发 |
| --- | --- | --- |
| JUNKDOGE-JOE | `recoveryId` 检查点（保存工程快照 + 失败脚本）、`ae_toolSave` 把成功脚本沉淀为可复用工具、多实例发现与路由、只读 worker 在快照上预览 | 给 `aebridge` 增加"失败现场保留 + 可恢复快照"；把 `flows_ae` 的成功脚本沉淀为示例库 |
| a-y-ibrahim | 全量 matchName 语言无关；每命令 ID；桥健康检查 `check-bridge`；`aerender` 后台渲染 | 本仓库 `TEMPLATE_ALIAS` 仍写死中文模板名（`高品质`/`无损`…），应改为按 `om.templates` 关键字匹配（ProRes/QuickTime/Alpha/AVI），否则非中文 AE 不可用 |
| 23d1 | 每工具独立 undo 组；`ae_save_frame` 返回图片给模型看；属性路径支持显示名与 matchName | `ae_mcp.py` 目前没有暴露"渲染单帧返回给模型"的工具，可补 `ae_snap`；Windows `-r` 提前返回的实测提醒：批处理桥不能假设进程退出即脚本完成（本仓库因 `-noui` 自动退出而成立，若改复用实例需轮询 result.json） |
| HeroicSwan | `ensure` 启动桥 + 心跳看门狗；多帧 QA 与审批门；编辑规划/导出预设 | 可加"渲染后多帧联系表 + 自动 QA 报告"作为流程输出的一部分（本仓库已生成联系表，但未做自动异常判定） |
| VolksRat71 | 用 `Layer.id` 稳定寻址（AE 22.0+）；HTTP MCP 加 Bearer token；素材清单 | 目前按图层名寻址，同名/重命名会失效；可引入 `layer_id` 优先、名称回退 |
| nexrender | 数据驱动任务（JSON job）、动作插件链、任务库/HTTP API/多机渲染农场 | 本仓库的 `render()` 可拆出"任务队列 + 后处理动作"层，支持批量变体与多机分发 |
| ishu86 | 弹簧物理预设、表达式/效果模板库、Claude Skill 文件 | 本仓库已有 12 个文字预设与 `quick_effect`，可扩充弹簧/循环/物理表达式预设 |

## 6. 结论

1. **GitHub 主流是"实时会话 MCP"与"aerender 渲染编排"两条路线**：前者让大模型在已打开的 AE 里读写工程、截帧自检（Dakkshin 1037★、JUNKDOGE 115★、Engine-Room 64★、ishu86 62★ 等）；后者解决模板化批量出片（nexrender 1867★）。两者都不以"覆盖教学大纲全部操作 + 机器可验证"为目标。
2. **能力差距最大的是 2.5 蒙版动画/文字轮廓/自动追踪、2.8 抠像与跟踪、2.9 粒子与插件等价、2.10 渲染后校验**：这些在现有 MCP 项目中基本缺失或只能靠任意脚本逃生口。
3. **ae-agent 的差异点是"确定性执行层 + 验收闭环"**：77 项操作契约、每 op 结构化结果与 undo 隔离、Python 侧 CV/字体计算回写 AE、渲染后像素断言与真值误差验证。代价是缺少实时交互、多实例、视觉自检工具与社区生态。
4. **最值得补的三件事**：① 输出模板按 `om.templates` 关键字匹配实现语言无关；② MCP 暴露 `ae_snap` 单帧回传与多帧 QA 报告；③ 图层按 `Layer.id` 寻址 + 失败现场/检查点恢复。
