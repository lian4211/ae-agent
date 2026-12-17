"""ae.py —— 驱动 Adobe After Effects 的声明式 Python API

用法一（逐条执行，每条 = 一次 AE 无界面批处理，约 6~17 秒）：
    import ae
    a = ae.AE(project="out/demo.aep")
    a.new_project()
    a.new_comp("main", width=1280, height=720, frame_rate=30, duration=4)
    a.add_solid("main", name="bg", color="#102040")
    a.add_text_layer("main", name="title", text="你好 AE", font="MicrosoftYaHei", font_size=72, fill_color="#FFFFFF", position=[200, 360])
    a.render("main", "out/demo.mp4")
    print(a.info()["comps"][0]["layers"])

用法二（批量：多条操作打包进一次 AE 启动，秒级完成整条流程）：
    with a.batch() as b:
        b.add_keyframe("main", "title", "position", 0, [200, 360])
        b.add_keyframe("main", "title", "position", 1, [600, 360], mode="easy_ease")
        b.motion_blur("main", layer="title")
    # 退出 with 时一次性执行；结果在 a.last_results

每个方法对应需求文档中的一个操作 ID（见 OP_CATALOG），返回值是运行时给出的
结构化 data（dict）；失败抛 OpError（含 op / error / line）。
"""
import glob
import json
import os
import shutil
import subprocess
import time
from contextlib import contextmanager

import aebridge

HERE = os.path.dirname(os.path.abspath(__file__))


# --------------------------------------------------------------------------
# 操作目录（与需求文档 2.1~2.10 一一对应）
# --------------------------------------------------------------------------
OP_CATALOG = {
    "P-01": ("2.1 项目与素材管理", "新建/打开项目"),
    "P-02": ("2.1 项目与素材管理", "导入素材"),
    "P-03": ("2.1 项目与素材管理", "导入序列帧并设置帧率"),
    "P-04": ("2.1 项目与素材管理", "解析/替换素材"),
    "P-05": ("2.1 项目与素材管理", "创建文件夹并整理素材"),
    "P-06": ("2.1 项目与素材管理", "保存工程/另存为"),
    "C-01": ("2.2 合成与时间线基础", "新建合成"),
    "C-02": ("2.2 合成与时间线基础", "从素材新建合成"),
    "C-03": ("2.2 合成与时间线基础", "将素材添加到时间线"),
    "C-04": ("2.2 合成与时间线基础", "设置工作区范围"),
    "C-05": ("2.2 合成与时间线基础", "预览播放控制"),
    "C-06": ("2.2 合成与时间线基础", "调整合成预览显示"),
    "L-01": ("2.3 图层基础操作", "新建图层（纯色/文字/形状/空对象/调整层/摄像机/灯光）"),
    "L-02": ("2.3 图层基础操作", "选择/移动/缩放/旋转图层"),
    "L-03": ("2.3 图层基础操作", "设置图层基础属性"),
    "L-04": ("2.3 图层基础操作", "图层排序与时间编辑"),
    "L-05": ("2.3 图层基础操作", "裁剪/复制/拆分图层"),
    "L-06": ("2.3 图层基础操作", "图层开关控制"),
    "L-07": ("2.3 图层基础操作", "设置图层时间属性"),
    "L-08": ("2.3 图层基础操作", "父子链接"),
    "K-01": ("2.4 关键帧与动画", "添加/删除关键帧"),
    "K-02": ("2.4 关键帧与动画", "修改关键帧值与时间"),
    "K-03": ("2.4 关键帧与动画", "关键帧导航"),
    "K-04": ("2.4 关键帧与动画", "应用关键帧辅助（缓入/缓出/缓动）"),
    "K-05": ("2.4 关键帧与动画", "编辑速度曲线（图表编辑器）"),
    "K-06": ("2.4 关键帧与动画", "动态草图绘制路径"),
    "K-07": ("2.4 关键帧与动画", "路径平滑"),
    "K-08": ("2.4 关键帧与动画", "自动定向（沿路径）"),
    "K-09": ("2.4 关键帧与动画", "开启运动模糊"),
    "M-01": ("2.5 蒙版与遮罩", "创建形状/钢笔蒙版"),
    "M-02": ("2.5 蒙版与遮罩", "编辑蒙版顶点与形状"),
    "M-03": ("2.5 蒙版与遮罩", "设置蒙版属性"),
    "M-04": ("2.5 蒙版与遮罩", "蒙版路径动画"),
    "M-05": ("2.5 蒙版与遮罩", "多蒙版混合模式"),
    "M-06": ("2.5 蒙版与遮罩", "轨道遮罩设置"),
    "M-07": ("2.5 蒙版与遮罩", "文字创建轮廓蒙版"),
    "M-08": ("2.5 蒙版与遮罩", "自动追踪生成蒙版"),
    "M-09": ("2.5 蒙版与遮罩", "复制蒙版路径到属性"),
    "T-01": ("2.6 文字", "创建文字图层（点/段落文本）"),
    "T-02": ("2.6 文字", "设置字符样式"),
    "T-03": ("2.6 文字", "设置段落样式"),
    "T-04": ("2.6 文字", "创建路径文字"),
    "T-05": ("2.6 文字", "设置路径文字属性"),
    "T-06": ("2.6 文字", "添加文字动画制作器"),
    "T-07": ("2.6 文字", "设置范围选择器与高级选项"),
    "T-08": ("2.6 文字", "应用文字动画预设"),
    "E-01": ("2.7 表达式", "添加/编辑/启停表达式"),
    "E-02": ("2.7 表达式", "属性关联（Pick Whip）"),
    "E-03": ("2.7 表达式", "wiggle 随机抖动"),
    "E-04": ("2.7 表达式", "random 随机数"),
    "E-05": ("2.7 表达式", "time 时间驱动动画"),
    "E-06": ("2.7 表达式", "index 序号驱动"),
    "E-07": ("2.7 表达式", "表达式控制器（滑块控制）"),
    "R-01": ("2.8 抠像与跟踪", "Keylight 抠像取色"),
    "R-02": ("2.8 抠像与跟踪", "Keylight 参数修边"),
    "R-03": ("2.8 抠像与跟踪", "Keylight 溢色/颜色校正"),
    "R-04": ("2.8 抠像与跟踪", "内外遮罩辅助抠像"),
    "R-05": ("2.8 抠像与跟踪", "运动跟踪（点跟踪）"),
    "R-06": ("2.8 抠像与跟踪", "应用跟踪数据"),
    "R-07": ("2.8 抠像与跟踪", "稳定跟踪/变形稳定器"),
    "R-08": ("2.8 抠像与跟踪", "蒙版跟踪"),
    "R-09": ("2.8 抠像与跟踪", "人脸跟踪"),
    "R-10": ("2.8 抠像与跟踪", "3D 摄像机跟踪"),
    "V-01": ("2.9 特效与插件", "添加/调整效果"),
    "V-02": ("2.9 特效与插件", "粒子发射器设置"),
    "V-03": ("2.9 特效与插件", "粒子属性设置"),
    "V-04": ("2.9 特效与插件", "粒子贴图/时间采样"),
    "V-05": ("2.9 特效与插件", "粒子物理/辅助系统"),
    "V-06": ("2.9 特效与插件", "Deep Glow 发光"),
    "V-07": ("2.9 特效与插件", "CC Toner 调色"),
    "V-08": ("2.9 特效与插件", "VC Color Vibrance 上色"),
    "V-09": ("2.9 特效与插件", "亮度键抠图"),
    "V-10": ("2.9 特效与插件", "高斯模糊/填充等常用效果"),
    "O-01": ("2.10 渲染导出", "添加到渲染队列"),
    "O-02": ("2.10 渲染导出", "设置输出模块"),
    "O-03": ("2.10 渲染导出", "设置输出路径并渲染"),
    "O-04": ("2.10 渲染导出", "导出结果校验"),
}


class AEError(RuntimeError):
    pass


class OpError(AEError):
    def __init__(self, op, result):
        self.op = op
        self.result = result
        super().__init__("[%s] %s" % (op, result.get("error") or "操作失败"))


def track_point(frames, x, y, **kw):
    """R-05 点跟踪（Python 侧计算，不启动 AE）：返回 [{time,x,y,score,ok}]。

    frames 为帧图路径列表或图像列表；结果可直接交给 AE.apply_tracking 写入关键帧（R-06）。
    """
    import aetrack
    return aetrack.track_point(frames, x, y, **kw)


def find_tool(name):
    """定位 ffmpeg / ffprobe（PATH 或 WinGet 安装目录）。"""
    p = shutil.which(name)
    if p:
        return p
    base = os.environ.get("LOCALAPPDATA", "")
    pats = [
        os.path.join(base, "Microsoft", "WinGet", "Packages", "*FFmpeg*", "**", "bin", name + ".exe"),
        os.path.join(base, "Microsoft", "WinGet", "Links", name + ".exe"),
    ]
    for pat in pats:
        hits = glob.glob(pat, recursive=True)
        if hits:
            return hits[0]
    raise FileNotFoundError("未找到 %s，请安装 FFmpeg 并加入 PATH" % name)


class AE:
    def __init__(self, project=None, exe=None, timeout=240, auto_save=True,
                 raise_on_error=True):
        self.project = os.path.abspath(project) if project else None
        self.exe = exe
        self.timeout = timeout
        self.auto_save = auto_save
        self.raise_on_error = raise_on_error
        self._queue = None
        self.last_run = None
        self.last_results = []
        self.history = []

    # ------------------------------------------------------------------ 基础设施
    def _task(self, ops, save=True, new=False):
        task = {"ops": ops}
        if self.project and not new:
            if os.path.exists(self.project):
                task["open"] = self.project
            else:
                task["new"] = True
            if save and self.auto_save:
                task["save"] = self.project
        elif self.project and new:
            task["new"] = True
            if save and self.auto_save:
                task["save"] = self.project
        return task

    def _execute(self, ops, save=True, new=False, keep=False):
        task = self._task(ops, save=save, new=new)
        r = aebridge.run_task(task, timeout=self.timeout, exe=self.exe, keep=keep)
        results = r.get("results") or []
        if not results and not r.get("ok"):
            raise AEError("AE 批处理失败: %s" % (r.get("error") or "未知错误"))
        if not r.get("ok") and r.get("error"):
            # 任务级失败（如保存失败）
            err = {"op": "TASK", "ok": False, "error": r.get("error"), "line": r.get("line")}
            results.append(err)
            if self.raise_on_error:
                raise OpError("TASK", err)
        self.last_run = r
        self.last_results = results
        for x in results:
            self.history.append({"op": x.get("op"), "ok": x.get("ok"),
                                 "ms": x.get("ms"), "error": x.get("error")})
        return results

    def _do(self, op, **params):
        item = {"op": op, "params": {k: v for k, v in params.items() if v is not None or k in ("parent", "layer", "mask")}}
        # 显式 None 有语义的参数（如 parent=None 解除父子、mask=None）需要保留：
        # 调用方通过 _do_keep 传入；这里统一保留所有显式传入的 None
        item["params"] = dict(params)
        if self._queue is not None:
            self._queue.append(item)
            return None
        res = self._execute([item])[0]
        if not res.get("ok"):
            if self.raise_on_error:
                raise OpError(op, res)
            return {"ok": False, "error": res.get("error"), "op": op}
        return res.get("data")

    def batch(self):
        """批量上下文：with ae.batch(): 内的调用排队，退出时一次执行。"""
        return self

    def __enter__(self):
        self._queue = []
        return self

    def __exit__(self, exc_type, exc, tb):
        q = self._queue
        self._queue = None
        if exc_type is not None or not q:
            return False
        self._execute(q)
        if self.raise_on_error:
            for x in self.last_results:
                if not x.get("ok"):
                    raise OpError(x.get("op"), x)
        return False

    def flush(self):
        """若处于批量上下文，立即执行已排队操作。"""
        if self._queue is not None and self._queue:
            q = self._queue
            self._queue = []
            self._execute(q)
            return self.last_results
        return []

    # ------------------------------------------------------------------ 2.1 项目与素材
    def new_project(self, path=None):
        """P-01 新建项目（全新 AE 实例）并绑定/保存到 path。"""
        if path:
            self.project = os.path.abspath(path)
        res = self._execute([{"op": "P-01", "params": {"action": "new"}}], save=True, new=True)
        if not res[0].get("ok"):
            raise OpError("P-01", res[0])
        return res[0].get("data")

    def open_project(self, path):
        """P-01 打开已有工程并绑定为当前工程。"""
        self.project = os.path.abspath(path)
        return self._do("P-01", action="open", path=self.project)

    def import_footage(self, path, folder=None, name=None):
        """P-02 导入素材（视频/图片/音频）。"""
        return self._do("P-02", path=os.path.abspath(path), folder=folder, name=name)

    def import_sequence(self, path, fps=None, folder=None, name=None,
                        force_alphabetical=True, start=None):
        """P-03 导入序列帧并设置帧率（path 可为首帧或含 %04d / #### 的模式）。"""
        return self._do("P-03", path=path, fps=fps, folder=folder, name=name,
                        force_alphabetical=force_alphabetical, start=start)

    def interpret_footage(self, item, fps=None, alpha_mode=None, loop=None):
        """P-04 解析素材（改帧率解释 / Alpha 模式 / 循环次数）。"""
        return self._do("P-04", action="interpret", item=item, fps=fps,
                        alpha_mode=alpha_mode, loop=loop)

    def replace_footage(self, item, new_path):
        """P-04 替换素材源文件。"""
        return self._do("P-04", action="replace", item=item,
                        new_path=os.path.abspath(new_path))

    def organize_items(self, folder_name, items, parent=None):
        """P-05 创建文件夹并归类素材。"""
        return self._do("P-05", folder_name=folder_name, items=items, parent=parent)

    def save_project(self, path=None):
        """P-06 保存/另存为工程。"""
        return self._do("P-06", path=os.path.abspath(path) if path else None)

    def info(self, details=False):
        """诊断：项目结构（合成/图层/效果/蒙版/文本）快照。"""
        return self._do("INFO", details=details)

    # ------------------------------------------------------------------ 2.2 合成与时间线
    def new_comp(self, name, width=1920, height=1080, frame_rate=30,
                 duration=10, bg_color=None, pixel_aspect=1):
        """C-01 新建合成。"""
        return self._do("C-01", name=name, width=width, height=height,
                        frame_rate=frame_rate, duration=duration,
                        bg_color=bg_color, pixel_aspect=pixel_aspect)

    def comp_from_footage(self, item, name=None, add_layer=True, bg_color=None):
        """C-02 从素材新建匹配合成。"""
        return self._do("C-02", item=item, name=name, add_layer=add_layer, bg_color=bg_color)

    def add_to_timeline(self, comp, item, time=0, index=None, name=None):
        """C-03 将素材/预合成添加到时间线。"""
        return self._do("C-03", comp=comp, item=item, time=time, index=index, name=name)

    def set_work_area(self, comp, start, end):
        """C-04 设置工作区范围 [start, end]（秒）。"""
        return self._do("C-04", comp=comp, start=start, end=end)

    def preview_control(self, comp, action="goto", time=None, step=1,
                        frames=6, preview_dir=None):
        """C-05 预览控制：goto/first/last/next/prev/pause/play（play 可导出预览帧）。"""
        return self._do("C-05", comp=comp, action=action, time=time, step=step,
                        frames=frames, preview_dir=os.path.abspath(preview_dir) if preview_dir else None)

    def preview_display(self, comp, resolution=None, guides=None, guides_locked=None,
                        guide_add=None, transparency_grid=None, rulers=None, zoom=None):
        """C-06 调整预览显示（分辨率/参考线等，不改变最终内容）。"""
        return self._do("C-06", comp=comp, resolution=resolution, guides=guides,
                        guides_locked=guides_locked, guide_add=guide_add,
                        transparency_grid=transparency_grid, rulers=rulers, zoom=zoom)

    def snap(self, comp, times, out_dir, prefix="snap"):
        """用 saveFrameToPng 快速导出若干时间点静帧（PNG，异步落盘已等待）。"""
        return self._do("C-05", comp=comp, action="snap",
                        times=list(times), out_dir=os.path.abspath(out_dir), prefix=prefix)

    # ------------------------------------------------------------------ 2.3 图层
    def add_layer(self, comp, type="solid", **kw):
        """L-01 新建图层：solid / text / shape / null / adjustment / camera / light / precomp。"""
        return self._do("L-01", comp=comp, type=type, **kw)

    def add_solid(self, comp, name=None, width=None, height=None, color="#FFFFFF",
                  duration=None, position=None):
        return self._do("L-01", comp=comp, type="solid", name=name, width=width,
                        height=height, color=color, duration=duration, position=position)

    def add_text_layer(self, comp, text, name=None, **style):
        """L-01 新建文字图层（style 字段同 T-02，另可给 position）。"""
        return self._do("L-01", comp=comp, type="text", text=text, name=name, **style)

    def add_shape_layer(self, comp, name=None):
        return self._do("L-01", comp=comp, type="shape", name=name)

    def add_null(self, comp, name=None, duration=None):
        return self._do("L-01", comp=comp, type="null", name=name, duration=duration)

    def add_adjustment_layer(self, comp, name=None, width=None, height=None, duration=None):
        return self._do("L-01", comp=comp, type="adjustment", name=name, width=width,
                        height=height, duration=duration)

    def add_camera(self, comp, name=None, position=None, zoom=None):
        return self._do("L-01", comp=comp, type="camera", name=name, position=position, zoom=zoom)

    def add_light(self, comp, name=None, position=None):
        return self._do("L-01", comp=comp, type="light", name=name, position=position)

    def transform_layer(self, comp, layer, anchor=None, position=None, scale=None,
                        rotation=None, order=None):
        """L-02 选择/移动/缩放/旋转图层（order: top/bottom/序号/above:层/below:层）。"""
        return self._do("L-02", comp=comp, layer=layer, anchor=anchor, position=position,
                        scale=scale, rotation=rotation, order=order)

    def set_layer_props(self, comp, layer, props):
        """L-03 设置图层基础属性：props={'position':..,'opacity':..,'rotation':..} 等。"""
        return self._do("L-03", comp=comp, layer=layer, props=props)

    def layer_timing(self, comp, layer, order=None, in_point=None, out_point=None, start_time=None):
        """L-04 图层排序与出入点/起始时间编辑。"""
        return self._do("L-04", comp=comp, layer=layer, order=order, in_point=in_point,
                        out_point=out_point, start_time=start_time)

    def edit_layer(self, comp, layer, action="trim", in_point=None, out_point=None,
                   time=None, name=None):
        """L-05 裁剪(trim)/复制(duplicate)/拆分(split at time)。"""
        return self._do("L-05", comp=comp, layer=layer, action=action, in_point=in_point,
                        out_point=out_point, time=time, name=name)

    def layer_switches(self, comp, layer, switches):
        """L-06 图层开关：enabled/solo/locked/shy/motion_blur/adjustment/three_d/frame_blending/guide_layer/blending_mode/quality。"""
        return self._do("L-06", comp=comp, layer=layer, switches=switches)

    def layer_time_props(self, comp, layer, stretch=None, start_time=None, in_point=None,
                         out_point=None, time_remap=None, time_remap_keys=None, mode=None):
        """L-07 图层时间属性：伸缩/时间重映射。"""
        return self._do("L-07", comp=comp, layer=layer, stretch=stretch, start_time=start_time,
                        in_point=in_point, out_point=out_point, time_remap=time_remap,
                        time_remap_keys=time_remap_keys, mode=mode)

    def parent_layer(self, comp, layer, parent, jump=False):
        """L-08 父子链接（parent=None 解除）。"""
        return self._do("L-08", comp=comp, layer=layer, parent=parent, jump=jump)

    # ------------------------------------------------------------------ 2.4 关键帧
    def add_keyframe(self, comp, layer, prop, time, value=None, mode=None):
        """K-01 添加单个关键帧（mode 可给 easy_ease/ease_in/ease_out/linear/hold）。"""
        return self._do("K-01", comp=comp, layer=layer, prop=prop, action="add",
                        time=time, value=value, mode=mode)

    def add_keyframes(self, comp, layer, prop, keys, mode=None):
        """K-01 批量写入关键帧：keys=[{'time':..,'value':..,'mode':..}]。"""
        return self._do("K-01", comp=comp, layer=layer, prop=prop, action="add_many",
                        keys=keys, mode=mode)

    def remove_keyframe(self, comp, layer, prop, key_index=None, time=None):
        """K-01 删除关键帧（按序号或时间）。"""
        return self._do("K-01", comp=comp, layer=layer, prop=prop, action="remove",
                        key_index=key_index, time=time)

    def clear_keyframes(self, comp, layer, prop):
        """K-01 清除属性全部关键帧。"""
        return self._do("K-01", comp=comp, layer=layer, prop=prop, action="clear")

    def modify_keyframe(self, comp, layer, prop, key_index=None, time=None,
                        value=None, new_time=None, mode=None):
        """K-02 修改关键帧值/时间。"""
        return self._do("K-02", comp=comp, layer=layer, prop=prop, key_index=key_index,
                        time=time, value=value, new_time=new_time, mode=mode)

    def navigate_keyframe(self, comp, layer, prop, direction="next", from_time=None,
                          key_index=None):
        """K-03 关键帧导航（并把时间指针定位到该关键帧）。"""
        return self._do("K-03", comp=comp, layer=layer, prop=prop, direction=direction,
                        from_time=from_time, key_index=key_index)

    def keyframe_ease(self, comp, layer, prop, mode="easy_ease", key_indexes=None,
                      key_index=None, in_speed=None, in_influence=None,
                      out_speed=None, out_influence=None):
        """K-04 关键帧辅助：easy_ease / ease_in / ease_out / linear / hold / bezier / auto / custom。"""
        return self._do("K-04", comp=comp, layer=layer, prop=prop, mode=mode,
                        key_indexes=key_indexes, key_index=key_index,
                        in_speed=in_speed, in_influence=in_influence,
                        out_speed=out_speed, out_influence=out_influence)

    def keyframe_curve(self, comp, layer, prop, key_index=None, time=None,
                       in_speed=None, in_influence=None, out_speed=None,
                       out_influence=None, samples=None):
        """K-05 图表编辑器：设置关键帧进出速度/影响并采样速度曲线。"""
        return self._do("K-05", comp=comp, layer=layer, prop=prop, key_index=key_index,
                        time=time, in_speed=in_speed, in_influence=in_influence,
                        out_speed=out_speed, out_influence=out_influence, samples=samples)

    def motion_sketch(self, comp, layer, points, duration=None, start=None,
                      prop="position", closed=False, mode="linear", samples=None):
        """K-06 动态草图：把绘制的点列变成位置关键帧路径。"""
        return self._do("K-06", comp=comp, layer=layer, prop=prop, points=points,
                        duration=duration, start=start, closed=closed, mode=mode, samples=samples)

    def smooth_path(self, comp, layer, prop="position", strength=1.0, iterations=1,
                    from_key=None, to_key=None, spatial_bezier=True):
        """K-07 路径平滑（移动平均 + 空间自动贝塞尔）。"""
        return self._do("K-07", comp=comp, layer=layer, prop=prop, strength=strength,
                        iterations=iterations, from_key=from_key, to_key=to_key,
                        spatial_bezier=spatial_bezier)

    def auto_orient(self, comp, layer, mode="along_path"):
        """K-08 自动定向：along_path / camera / characters / none。"""
        return self._do("K-08", comp=comp, layer=layer, mode=mode)

    def motion_blur(self, comp, layer=None, comp_on=True, layer_on=True,
                    shutter_angle=None, shutter_phase=None, samples=None):
        """K-09 开启运动模糊（合成 + 图层开关）。"""
        return self._do("K-09", comp=comp, layer=layer, comp_on=comp_on, layer_on=layer_on,
                        shutter_angle=shutter_angle, shutter_phase=shutter_phase, samples=samples)

    # ------------------------------------------------------------------ 2.5 蒙版
    def mask_create(self, comp, layer, shape="ellipse", name=None, mode=None,
                    feather=None, opacity=None, expansion=None, inverted=None, **spec):
        """M-01 创建蒙版：shape 可为 rect/ellipse/polygon/star/path 或完整 spec 字典。"""
        return self._do("M-01", comp=comp, layer=layer, shape=shape, name=name, mode=mode,
                        feather=feather, opacity=opacity, expansion=expansion,
                        inverted=inverted, **spec)

    def mask_edit(self, comp, layer, mask, action="smooth", **kw):
        """M-02 编辑蒙版顶点：add_vertex/remove_vertex/set_vertex/move_vertex/smooth/corner/transform。"""
        return self._do("M-02", comp=comp, layer=layer, mask=mask, action=action, **kw)

    def mask_props(self, comp, layer, mask, feather=None, opacity=None, expansion=None,
                   inverted=None, mode=None, rotoBezier=None, locked=None, name=None, color=None):
        """M-03 设置蒙版属性（路径/反转/羽化/不透明度/扩展/模式）。"""
        return self._do("M-03", comp=comp, layer=layer, mask=mask, feather=feather,
                        opacity=opacity, expansion=expansion, inverted=inverted, mode=mode,
                        rotoBezier=rotoBezier, locked=locked, name=name, color=color)

    def mask_animate(self, comp, layer, mask, keys, mode=None):
        """M-04 蒙版路径动画：keys=[{'time':..,'shape':spec}]。"""
        return self._do("M-04", comp=comp, layer=layer, mask=mask, keys=keys, mode=mode)

    def mask_modes(self, comp, layer, masks=None, create=None):
        """M-05 多蒙版混合模式：masks=[{'mask':..,'mode':'add|subtract|intersect|lighten|darken|difference'}]。"""
        return self._do("M-05", comp=comp, layer=layer, masks=masks, create=create)

    def track_matte(self, comp, layer, matte=None, type="alpha"):
        """M-06 轨道遮罩：alpha/alpha_inverted/luma/luma_inverted/none。"""
        return self._do("M-06", comp=comp, layer=layer, matte=matte, type=type)

    def mask_to_property(self, comp, layer, mask, target_prop="position",
                         target_layer=None, mode="vertex", vertex_index=0, name=None):
        """M-09 复制蒙版路径到属性（position 或形状图层 path）。"""
        return self._do("M-09", comp=comp, layer=layer, mask=mask, target_prop=target_prop,
                        target_layer=target_layer, mode=mode, vertex_index=vertex_index, name=name)

    def mask_from_text(self, comp, text, font="yahei", size=120, x=0, y=0, align="left",
                       layer=None, name=None, color="#FFFFFF", prefix=None, feather=None,
                       replace_existing=False, **outline_kw):
        """M-07 文字创建轮廓蒙版：aemask.text_outlines 取字形轮廓 → 写入 AE 蒙版。

        不传 layer 时会新建一个纯色层承载蒙版；返回 {layer, created_layer, masks, num_masks, outlines}。
        """
        import aemask
        out = aemask.text_outlines(text, font=font, size=size, x=x, y=y, align=align, **outline_kw)
        res = self._do("M-07", comp=comp, layer=layer, contours=out["contours"], name=name,
                       color=color, prefix=prefix, feather=feather,
                       replace_existing=replace_existing)
        if isinstance(res, dict):
            res["outlines"] = {"num_contours": out["num_contours"], "num_points": out["num_points"],
                               "bbox": out["bbox"], "font_path": out["font_path"]}
        return res

    def mask_from_image(self, comp, layer, image, x=0, y=0, scale=1.0, mode="alpha",
                        threshold=None, invert=False, min_area=40, epsilon=1.5, blur=None,
                        prefix=None, feather=None, replace_existing=True, **trace_kw):
        """M-08 自动追踪生成蒙版：aemask.auto_trace 取轮廓 → 写成目标图层的蒙版。"""
        import aemask
        out = aemask.auto_trace(image, x=x, y=y, scale=scale, mode=mode, threshold=threshold,
                                invert=invert, min_area=min_area, epsilon=epsilon, blur=blur,
                                **trace_kw)
        res = self._do("M-08", comp=comp, layer=layer, contours=out["contours"],
                       prefix=prefix, feather=feather, replace_existing=replace_existing)
        if isinstance(res, dict):
            res["trace"] = {"num_contours": out["num_contours"], "num_points": out["num_points"],
                            "bbox": out["bbox"], "area_ratio": out["area_ratio"]}
        return res

    # ------------------------------------------------------------------ 2.6 文字
    def text_create(self, comp, text, name=None, kind="point", position=None, **style):
        """T-01 创建文字图层（kind=point/box；style 同 T-02）。"""
        return self._do("T-01", comp=comp, text=text, name=name, kind=kind,
                        position=position, **style)

    def text_style(self, comp, layer, **style):
        """T-02 设置字符样式：font/font_size/fill_color/stroke_color/stroke_width/tracking/leading/baseline_shift/..."""
        return self._do("T-02", comp=comp, layer=layer, **style)

    def text_info(self, comp, layer):
        """读取文字图层当前 TextDocument。"""
        return self._do("T-02", comp=comp, layer=layer)

    def text_paragraph(self, comp, layer, justification=None, leading=None, **kw):
        """T-03 段落样式（对齐/行距；缩进等字段 AE 脚本不可写，会在结果 unsupported 中列出）。"""
        return self._do("T-03", comp=comp, layer=layer, justification=justification,
                        leading=leading, **kw)

    def text_path(self, comp, layer, mask=None, shape="line", **kw):
        """T-04 创建路径文字（新建/复用蒙版并绑定到文字路径）。"""
        return self._do("T-04", comp=comp, layer=layer, mask=mask, shape=shape, **kw)

    def text_path_options(self, comp, layer, reverse=None, perpendicular=None,
                          force_align=None, first_margin=None, last_margin=None):
        """T-05 路径文字属性。"""
        return self._do("T-05", comp=comp, layer=layer, reverse=reverse,
                        perpendicular=perpendicular, force_align=force_align,
                        first_margin=first_margin, last_margin=last_margin)

    def text_animator(self, comp, layer, name=None, properties=None, keys=None, mode=None):
        """T-06 添加文字动画制作器：properties={'position':[0,30,0],'opacity':0,...}。"""
        return self._do("T-06", comp=comp, layer=layer, name=name, properties=properties,
                        keys=keys, mode=mode)

    def text_selector(self, comp, layer, animator=None, start=None, end=None, offset=None,
                      units=None, advanced=None, keys=None, mode=None):
        """T-07 范围选择器与高级选项（start/end/offset、shape、缓和高低、随机排序）。"""
        return self._do("T-07", comp=comp, layer=layer, animator=animator, start=start,
                        end=end, offset=offset, units=units, advanced=advanced,
                        keys=keys, mode=mode)

    def text_preset(self, comp, layer, preset="fade_in", duration=None, start=None,
                    params=None, name=None, ease=None):
        """T-08 应用文字动画预设（内置预设库：fade_in/typewriter/slide_in/scale_in/wave/random_fade/blur_in/...）。
        name 为动画器名，缺省用语义化中文名（淡入/打字机/向上淡入...）。"""
        return self._do("T-08", comp=comp, layer=layer, preset=preset, duration=duration,
                        start=start, params=params, name=name, ease=ease)

    # ------------------------------------------------------------------ 2.7 表达式
    def set_expression(self, comp, layer, prop, expression=None, enabled=None, remove=False):
        """E-01 添加/编辑/启停/移除表达式。"""
        return self._do("E-01", comp=comp, layer=layer, prop=prop, expression=expression,
                        enabled=enabled, remove=remove)

    def pick_whip(self, comp, layer, prop, source_layer, source_prop="position",
                  source_comp=None, multiplier=None, offset=None):
        """E-02 属性关联（Pick Whip）。"""
        return self._do("E-02", comp=comp, layer=layer, prop=prop, source_layer=source_layer,
                        source_prop=source_prop, source_comp=source_comp,
                        multiplier=multiplier, offset=offset)

    def expr_wiggle(self, comp, layer, prop, freq=2, amp=10, octaves=1, seed=None):
        """E-03 wiggle 随机抖动。"""
        return self._do("E-03", comp=comp, layer=layer, prop=prop, freq=freq, amp=amp,
                        octaves=octaves, seed=seed)

    def expr_random(self, comp, layer, prop, min=0, max=100, seed=None, round=False,
                    timeless=True):
        """E-04 random 随机数。"""
        return self._do("E-04", comp=comp, layer=layer, prop=prop, min=min, max=max,
                        seed=seed, round=round, timeless=timeless)

    def expr_time(self, comp, layer, prop, mode="linear", rate=1, offset=0, base=None,
                  amp=None, phase=None):
        """E-05 time 时间驱动动画（linear/sine/cosine/loop）。"""
        return self._do("E-05", comp=comp, layer=layer, prop=prop, mode=mode, rate=rate,
                        offset=offset, base=base, amp=amp, phase=phase)

    def expr_index(self, comp, layer=None, layers=None, prop="opacity", multiplier=1,
                   offset=0, formula=None):
        """E-06 index 序号驱动（可对多个图层批量写入）。"""
        return self._do("E-06", comp=comp, layer=layer, layers=layers, prop=prop,
                        multiplier=multiplier, offset=offset, formula=formula)

    def add_controller(self, comp, layer, type="slider", name=None, value=None):
        """E-07 在图层上添加表达式控制器（slider/angle/checkbox/color/point/layer）。"""
        return self._do("E-07", comp=comp, layer=layer, action="add", type=type,
                        name=name, value=value)

    def bind_controller(self, comp, layer, target_layer=None, target_prop=None,
                        controller_layer=None, effect=None, param=None,
                        multiplier=None, offset=None):
        """E-07 把目标属性绑定到控制器（写入引用表达式）。"""
        return self._do("E-07", comp=comp, layer=layer, action="bind",
                        target_layer=target_layer, target_prop=target_prop,
                        controller_layer=controller_layer, effect=effect, param=param,
                        multiplier=multiplier, offset=offset)

    # ------------------------------------------------------------------ 2.8 抠像（AE 侧）
    def keylight_setup(self, comp, layer, screen_color, view=None, unpremultiply=None,
                       tolerance=None, thin_edge=None, feather=None, keylight=None, fallback=None):
        """R-01 抠像取色：默认直接添加内置「颜色键」(ADBE Color Key) 完成实际抠像（本机 -noui 下 Keylight 1.2 渲染不生效）；
        传 keylight=True 或 fallback=False 时写入 Keylight 1.2 参数（keylight=True 且 fallback 不为 False 时同时挂颜色键）。"""
        return self._do("R-01", comp=comp, layer=layer, screen_color=screen_color,
                        view=view, unpremultiply=unpremultiply, tolerance=tolerance,
                        thin_edge=thin_edge, feather=feather, keylight=keylight, fallback=fallback)

    def keylight_refine(self, comp, layer, **params):
        """R-02 抠像修边：Keylight 参数（screen_gain/screen_balance/clip_black/clip_white/shrink_grow/softness/pre_blur/...），
        并同步到颜色键（clip_black/white → 容差，shrink_grow → 薄化边缘，softness → 羽化边缘）。"""
        return self._do("R-02", comp=comp, layer=layer, **params)

    def keylight_despill(self, comp, layer, **params):
        """R-03 抠像溢色/颜色校正：despill_bias/alpha_bias/colour_correction/edge_correction/...（需已存在 Keylight 才写入参数）。"""
        return self._do("R-03", comp=comp, layer=layer, **params)

    def keylight_masks(self, comp, layer, inside_mask=None, outside_mask=None,
                       inside_softness=None, outside_softness=None):
        """R-04 内外遮罩辅助抠像（需已存在 Keylight；颜色键模式下请改用图层蒙版）。"""
        return self._do("R-04", comp=comp, layer=layer, inside_mask=inside_mask,
                        outside_mask=outside_mask, inside_softness=inside_softness,
                        outside_softness=outside_softness)

    # ------------------------------------------------------------------ 2.9 特效
    def add_effect(self, comp, layer, effect, params=None, name=None):
        """V-01 添加效果（effect 可为显示名/英文名/matchName）。"""
        return self._do("V-01", comp=comp, layer=layer, action="add", effect=effect,
                        params=params, name=name)

    def set_effect(self, comp, layer, effect, params):
        """V-01 调整效果参数。"""
        return self._do("V-01", comp=comp, layer=layer, action="set", effect=effect, params=params)

    def remove_effect(self, comp, layer, effect):
        """V-01 移除效果。"""
        return self._do("V-01", comp=comp, layer=layer, action="remove", effect=effect)

    def list_effects(self, comp, layer):
        """V-01 列出图层效果。"""
        return self._do("V-01", comp=comp, layer=layer, action="list")

    def particle_emitter(self, comp, layer, effect=None, params=None):
        """V-02 粒子发射器（CC Particle World / CC Particle Systems II）。"""
        return self._do("V-02", comp=comp, layer=layer, effect=effect, params=params)

    def particle_appearance(self, comp, layer, effect=None, params=None):
        """V-03 粒子属性（寿命/类型/大小/透明度/颜色）。"""
        return self._do("V-03", comp=comp, layer=layer, effect=effect, params=params)

    def particle_texture(self, comp, layer, texture_layer, time_mode=None, scatter=None,
                         align_to_direction=None, effect=None):
        """V-04 粒子贴图/时间采样（用图层作为粒子）。"""
        return self._do("V-04", comp=comp, layer=layer, texture_layer=texture_layer,
                        time_mode=time_mode, scatter=scatter,
                        align_to_direction=align_to_direction, effect=effect)

    def particle_physics(self, comp, layer, params=None, aux=None, effect=None):
        """V-05 粒子物理/辅助系统（重力/风/阻力/反弹；aux 生成第二发射器作辅助粒子）。"""
        return self._do("V-05", comp=comp, layer=layer, params=params, aux=aux, effect=effect)

    def deep_glow(self, comp, layer, radius=30, exposure=1.0, threshold=0.5, blend=None, params=None):
        """V-06 Deep Glow 发光（有插件用插件，否则内置发光等价实现）。"""
        return self._do("V-06", comp=comp, layer=layer, radius=radius, exposure=exposure,
                        threshold=threshold, blend=blend, params=params)

    def cc_toner(self, comp, layer, highlights=None, midtones=None, shadows=None,
                 brights=None, darktones=None, tones=None, blend=None):
        """V-07 CC Toner 调色（高光/中间调/阴影分区上色）。"""
        return self._do("V-07", comp=comp, layer=layer, highlights=highlights,
                        midtones=midtones, shadows=shadows, brights=brights,
                        darktones=darktones, tones=tones, blend=blend)

    def color_vibrance(self, comp, layer, vibrance=None, saturation=None,
                       brightness=None, contrast=None, params=None):
        """V-08 VC Color Vibrance 上色（插件缺失时用内置自然饱和度+亮度/对比度等价实现）。"""
        return self._do("V-08", comp=comp, layer=layer, vibrance=vibrance,
                        saturation=saturation, brightness=brightness, contrast=contrast,
                        params=params)

    def luma_key(self, comp, layer, key_type="darker", threshold=0, tolerance=0,
                 thin_edge=None, feather=None):
        """V-09 亮度键抠图。"""
        return self._do("V-09", comp=comp, layer=layer, key_type=key_type,
                        threshold=threshold, tolerance=tolerance, thin_edge=thin_edge,
                        feather=feather)

    def quick_effect(self, comp, layer, effect="gaussian_blur", params=None):
        """V-10 常用效果快捷：gaussian_blur/fill/tint/drop_shadow/ramp/turbulent_displace/glow/brightness_contrast/exposure/mosaic/twirl/noise/hue_saturation/curves。"""
        return self._do("V-10", comp=comp, layer=layer, effect=effect, params=params)

    # ------------------------------------------------------------------ 2.10 渲染导出
    def render_queue_add(self, comp, resolution="full", quality="best", time_span=None,
                         frame_blending=None, motion_blur=None, clear_existing=False):
        """O-01 添加到渲染队列（可设分辨率/质量/时间段）。"""
        return self._do("O-01", comp=comp, resolution=resolution, quality=quality,
                        time_span=time_span, frame_blending=frame_blending,
                        motion_blur=motion_blur, clear_existing=clear_existing)

    def output_module(self, file, template="high_quality", rq_index=None, settings=None):
        """O-02 设置输出模块（模板 + 输出路径）。"""
        return self._do("O-02", file=os.path.abspath(file), template=template,
                        rq_index=rq_index, settings=settings)

    def render_queue_render(self):
        """O-03 触发渲染队列渲染（阻塞直到完成）。"""
        return self._do("O-03")

    def verify_output(self):
        """O-04 校验渲染队列输出文件存在性与大小（深度校验用 aecheck.verify_media）。"""
        return self._do("O-04")

    def render(self, comp, output, template="high_quality", resolution="full",
               time_span=None, fps=None, crf=18, preset="medium", keep_master=False,
               master_path=None, verify=True, timeout=None):
        """O-01→O-02→O-03→O-04 端到端导出。

        output 后缀决定行为：
          .mp4        AE 渲染 ProRes 母版 → ffmpeg 转 H.264/AAC（faststart）
          .mov/.avi   直接输出 AE 母版
          目录/无后缀  导出 PNG 序列帧到该目录
        """
        if self._queue is not None:
            self.flush()
        old_timeout = self.timeout
        if timeout:
            self.timeout = timeout
        t0 = time.time()
        out = os.path.abspath(output)
        low = out.lower()
        frames_mode = (not os.path.splitext(out)[1]) or low.endswith("_frames") or os.path.isdir(out)
        mp4_mode = low.endswith(".mp4")
        mov_mode = low.endswith(".mov") or low.endswith(".avi")
        out_dir = os.path.dirname(out) if not frames_mode else os.path.dirname(out.rstrip("\\/"))
        os.makedirs(out_dir, exist_ok=True)
        if frames_mode:
            frames_dir = out
            os.makedirs(frames_dir, exist_ok=True)
            master = master_path or os.path.join(out_dir, "_master_" + os.path.basename(out.rstrip("\\/")) + ".mov")
        elif mp4_mode:
            master = master_path or os.path.join(out_dir, "_master_" + os.path.splitext(os.path.basename(out))[0] + ".mov")
        else:
            master = out if not master_path else master_path
        ops = [
            {"op": "O-01", "params": {"comp": comp, "resolution": resolution,
                                      "quality": "best", "clear_existing": True,
                                      "time_span": time_span}},
            {"op": "O-02", "params": {"template": template, "file": master}},
            {"op": "O-03", "params": {}},
        ]
        results = self._execute(ops, save=True)
        for x in results:
            if not x.get("ok"):
                if self.raise_on_error:
                    raise OpError(x.get("op"), x)
        rq_files = (results[2].get("data") or {}).get("files") or []
        if not os.path.exists(master) or os.path.getsize(master) == 0:
            raise AEError("AE 渲染未产出母版文件: %s（队列输出: %s）" % (master, rq_files))
        render_ms = (results[2].get("data") or {}).get("ms")
        res = {"ok": True, "comp": comp, "master": master, "render_ms": render_ms,
               "ae_elapsed": self.last_run.get("_elapsed"), "transcode_ms": None}
        if frames_mode:
            n = _ffmpeg_frames(master, frames_dir, fps=fps)
            res["output"] = frames_dir
            res["frames"] = n
        elif mp4_mode:
            t1 = time.time()
            _ffmpeg_to_mp4(master, out, crf=crf, preset=preset, fps=fps)
            res["transcode_ms"] = int((time.time() - t1) * 1000)
            res["output"] = out
            if not keep_master:
                try:
                    os.remove(master)
                    res["master"] = None
                except OSError:
                    pass
        else:
            res["output"] = master
        res["elapsed"] = round(time.time() - t0, 2)
        if verify and (not frames_mode):
            try:
                import aecheck
                res["probe"] = aecheck.verify_media(res["output"])
            except Exception as e:  # 校验失败不掩盖渲染结果
                res["probe_error"] = str(e)
        self.timeout = old_timeout
        return res

    # ------------------------------------------------------------------ 2.8 跟踪数据落盘（AE 侧）
    def apply_tracking(self, comp, layer, data, dims=("position",), mode="linear"):
        """R-06 把跟踪数据（[{time,x,y,rotation?,scale?}]）写成目标图层关键帧。"""
        return self._do("R-06", comp=comp, layer=layer, data=list(data),
                        dims=list(dims), mode=mode)

    def apply_stabilization(self, comp, layer, data, apply_to="position",
                            rotation=True, scale=True, mode="linear"):
        """R-07 把稳定修正量写成图层变换关键帧。"""
        return self._do("R-07", comp=comp, layer=layer, data=list(data),
                        apply_to=apply_to, rotation=rotation, scale=scale, mode=mode)

    def apply_mask_track(self, comp, layer, mask, data, base_shape=None):
        """R-08 把逐帧位移写成蒙版路径关键帧。"""
        return self._do("R-08", comp=comp, layer=layer, mask=mask, data=list(data),
                        base_shape=base_shape)

    def apply_face_track(self, comp, layer, data, dims=("position",), base_width=None,
                         scale_gain=None, offset_x=None, offset_y=None):
        """R-09 应用人脸跟踪结果（位置/缩放关键帧）。"""
        return self._do("R-09", comp=comp, layer=layer, data=list(data), dims=list(dims),
                        base_width=base_width, scale_gain=scale_gain,
                        offset_x=offset_x, offset_y=offset_y)

    def apply_camera_track(self, comp, data, create_camera=True, attach_layer=None,
                           null_layer=None, null_name=None, camera_name=None,
                           camera_distance=None):
        """R-10 把平面摄像机跟踪结果写成空对象+摄像机（并可选附着对象）。"""
        return self._do("R-10", comp=comp, data=list(data), create_camera=create_camera,
                        attach_layer=attach_layer, null_layer=null_layer,
                        null_name=null_name, camera_name=camera_name,
                        camera_distance=camera_distance)


# --------------------------------------------------------------------------
# ffmpeg 辅助
# --------------------------------------------------------------------------
def _ffmpeg_to_mp4(master, out, crf=18, preset="medium", fps=None, audio=True):
    ff = find_tool("ffmpeg")
    cmd = [ff, "-y", "-v", "error", "-i", master]
    if fps:
        cmd += ["-vf", "fps=%s" % fps]
    cmd += ["-c:v", "libx264", "-preset", preset, "-crf", str(crf),
            "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
    if audio:
        cmd += ["-c:a", "aac", "-b:a", "160k"]
    cmd += [out]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0 or not os.path.exists(out):
        raise AEError("ffmpeg 转码失败: %s" % (p.stderr or p.stdout)[-600:])
    return out


def _ffmpeg_frames(master, out_dir, fps=None, pattern="frame_%04d.png"):
    ff = find_tool("ffmpeg")
    for f in glob.glob(os.path.join(out_dir, "frame_*.png")):
        os.remove(f)
    cmd = [ff, "-y", "-v", "error", "-i", master]
    if fps:
        cmd += ["-vf", "fps=%s" % fps]
    cmd += [os.path.join(out_dir, pattern).replace("\\", "/")]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise AEError("ffmpeg 抽帧失败: %s" % (p.stderr or p.stdout)[-600:])
    return len(glob.glob(os.path.join(out_dir, "frame_*.png")))


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "ops":
        for k in OP_CATALOG:
            sec, name = OP_CATALOG[k]
            print("%s  %-18s %s" % (k, sec, name))
        print("共 %d 项操作" % len(OP_CATALOG))
    else:
        print("用法: python ae.py ops   # 列出操作目录")
        print("      python aebridge.py # 检查 AE 定位")
