# AE 操作目录 ↔ Python API 对照表（77 项）

> 由 `ae.OP_CATALOG` 与 `tests/test_catalog.py` 的 API_MAP 生成；每个操作 ID 都对应 AE 运行时 `R.OPS["ID"]`（R-05 为 Python 侧 `aetrack` 计算）。
> 调用方式：`a = ae.AE(project="out/demo.aep")` 后 `a.<方法>(...)`；批量用 `with a.batch():`。


## 2.1 项目与素材管理（6 项）

| 编号 | 操作 | Python 入口 | 运行时 | 说明 |
| --- | --- | --- | --- | --- |
| P-01 | 新建/打开项目 | `new_project(path=None)` | `R.OPS["P-01"]` | P-01 新建项目（全新 AE 实例）并绑定/保存到 path。 |
| P-02 | 导入素材 | `import_footage(path, folder=None, name=None)` | `R.OPS["P-02"]` | P-02 导入素材（视频/图片/音频）。 |
| P-03 | 导入序列帧并设置帧率 | `import_sequence(path, fps=None, folder=None, name=None, force_alphabetical=True, start=None)` | `R.OPS["P-03"]` | P-03 导入序列帧并设置帧率（path 可为首帧或含 %04d / #### 的模式）。 |
| P-04 | 解析/替换素材 | `interpret_footage(item, fps=None, alpha_mode=None, loop=None)`<br>`replace_footage(item, new_path)` | `R.OPS["P-04"]` | P-04 解析素材（改帧率解释 / Alpha 模式 / 循环次数）。 |
| P-05 | 创建文件夹并整理素材 | `organize_items(folder_name, items, parent=None)` | `R.OPS["P-05"]` | P-05 创建文件夹并归类素材。 |
| P-06 | 保存工程/另存为 | `save_project(path=None)` | `R.OPS["P-06"]` | P-06 保存/另存为工程。 |

## 2.2 合成与时间线基础（6 项）

| 编号 | 操作 | Python 入口 | 运行时 | 说明 |
| --- | --- | --- | --- | --- |
| C-01 | 新建合成 | `new_comp(name, width=1920, height=1080, frame_rate=30, duration=10, bg_color=None, pixel_aspect=1)` | `R.OPS["C-01"]` | C-01 新建合成。 |
| C-02 | 从素材新建合成 | `comp_from_footage(item, name=None, add_layer=True, bg_color=None)` | `R.OPS["C-02"]` | C-02 从素材新建匹配合成。 |
| C-03 | 将素材添加到时间线 | `add_to_timeline(comp, item, time=0, index=None, name=None)` | `R.OPS["C-03"]` | C-03 将素材/预合成添加到时间线。 |
| C-04 | 设置工作区范围 | `set_work_area(comp, start, end)` | `R.OPS["C-04"]` | C-04 设置工作区范围 [start, end]（秒）。 |
| C-05 | 预览播放控制 | `preview_control(comp, action='goto', time=None, step=1, frames=6, preview_dir=None)` | `R.OPS["C-05"]` | C-05 预览控制：goto/first/last/next/prev/pause/play（play 可导出预览帧）。 |
| C-06 | 调整合成预览显示 | `preview_display(comp, resolution=None, guides=None, guides_locked=None, guide_add=None, transparency_grid=None, rulers=None, zoom=None)` | `R.OPS["C-06"]` | C-06 调整预览显示（分辨率/参考线等，不改变最终内容）。 |

## 2.3 图层基础操作（8 项）

| 编号 | 操作 | Python 入口 | 运行时 | 说明 |
| --- | --- | --- | --- | --- |
| L-01 | 新建图层（纯色/文字/形状/空对象/调整层/摄像机/灯光） | `add_layer(comp, type='solid', **kw)`<br>`add_solid(comp, name=None, width=None, height=None, color='#FFFFFF', duration=None, position=None)`<br>`add_text_layer(comp, text, name=None, **style)`<br>`add_shape_layer(comp, name=None)`<br>`add_null(comp, name=None, duration=None)`<br>`add_adjustment_layer(comp, name=None, width=None, height=None, duration=None)`<br>`add_camera(comp, name=None, position=None, zoom=None)`<br>`add_light(comp, name=None, position=None)` | `R.OPS["L-01"]` | L-01 新建图层：solid / text / shape / null / adjustment / camera / light / precomp。 |
| L-02 | 选择/移动/缩放/旋转图层 | `transform_layer(comp, layer, anchor=None, position=None, scale=None, rotation=None, order=None)` | `R.OPS["L-02"]` | L-02 选择/移动/缩放/旋转图层（order: top/bottom/序号/above:层/below:层）。 |
| L-03 | 设置图层基础属性 | `set_layer_props(comp, layer, props)` | `R.OPS["L-03"]` | L-03 设置图层基础属性：props={'position':..,'opacity':..,'rotation':..} 等。 |
| L-04 | 图层排序与时间编辑 | `layer_timing(comp, layer, order=None, in_point=None, out_point=None, start_time=None)` | `R.OPS["L-04"]` | L-04 图层排序与出入点/起始时间编辑。 |
| L-05 | 裁剪/复制/拆分图层 | `edit_layer(comp, layer, action='trim', in_point=None, out_point=None, time=None, name=None)` | `R.OPS["L-05"]` | L-05 裁剪(trim)/复制(duplicate)/拆分(split at time)。 |
| L-06 | 图层开关控制 | `layer_switches(comp, layer, switches)` | `R.OPS["L-06"]` | L-06 图层开关：enabled/solo/locked/shy/motion_blur/adjustment/three_d/frame_blending/guide_layer/blending_mode/quality。 |
| L-07 | 设置图层时间属性 | `layer_time_props(comp, layer, stretch=None, start_time=None, in_point=None, out_point=None, time_remap=None, time_remap_keys=None, mode=None)` | `R.OPS["L-07"]` | L-07 图层时间属性：伸缩/时间重映射。 |
| L-08 | 父子链接 | `parent_layer(comp, layer, parent, jump=False)` | `R.OPS["L-08"]` | L-08 父子链接（parent=None 解除）。 |

## 2.4 关键帧与动画（9 项）

| 编号 | 操作 | Python 入口 | 运行时 | 说明 |
| --- | --- | --- | --- | --- |
| K-01 | 添加/删除关键帧 | `add_keyframe(comp, layer, prop, time, value=None, mode=None)`<br>`add_keyframes(comp, layer, prop, keys, mode=None)`<br>`remove_keyframe(comp, layer, prop, key_index=None, time=None)`<br>`clear_keyframes(comp, layer, prop)` | `R.OPS["K-01"]` | K-01 添加单个关键帧（mode 可给 easy_ease/ease_in/ease_out/linear/hold）。 |
| K-02 | 修改关键帧值与时间 | `modify_keyframe(comp, layer, prop, key_index=None, time=None, value=None, new_time=None, mode=None)` | `R.OPS["K-02"]` | K-02 修改关键帧值/时间。 |
| K-03 | 关键帧导航 | `navigate_keyframe(comp, layer, prop, direction='next', from_time=None, key_index=None)` | `R.OPS["K-03"]` | K-03 关键帧导航（并把时间指针定位到该关键帧）。 |
| K-04 | 应用关键帧辅助（缓入/缓出/缓动） | `keyframe_ease(comp, layer, prop, mode='easy_ease', key_indexes=None, key_index=None, in_speed=None, in_influence=None, out_speed=None, out_influence=None)` | `R.OPS["K-04"]` | K-04 关键帧辅助：easy_ease / ease_in / ease_out / linear / hold / bezier / auto / custom。 |
| K-05 | 编辑速度曲线（图表编辑器） | `keyframe_curve(comp, layer, prop, key_index=None, time=None, in_speed=None, in_influence=None, out_speed=None, out_influence=None, samples=None)` | `R.OPS["K-05"]` | K-05 图表编辑器：设置关键帧进出速度/影响并采样速度曲线。 |
| K-06 | 动态草图绘制路径 | `motion_sketch(comp, layer, points, duration=None, start=None, prop='position', closed=False, mode='linear', samples=None)` | `R.OPS["K-06"]` | K-06 动态草图：把绘制的点列变成位置关键帧路径。 |
| K-07 | 路径平滑 | `smooth_path(comp, layer, prop='position', strength=1.0, iterations=1, from_key=None, to_key=None, spatial_bezier=True)` | `R.OPS["K-07"]` | K-07 路径平滑（移动平均 + 空间自动贝塞尔）。 |
| K-08 | 自动定向（沿路径） | `auto_orient(comp, layer, mode='along_path')` | `R.OPS["K-08"]` | K-08 自动定向：along_path / camera / characters / none。 |
| K-09 | 开启运动模糊 | `motion_blur(comp, layer=None, comp_on=True, layer_on=True, shutter_angle=None, shutter_phase=None, samples=None)` | `R.OPS["K-09"]` | K-09 开启运动模糊（合成 + 图层开关）。 |

## 2.5 蒙版与遮罩（9 项）

| 编号 | 操作 | Python 入口 | 运行时 | 说明 |
| --- | --- | --- | --- | --- |
| M-01 | 创建形状/钢笔蒙版 | `mask_create(comp, layer, shape='ellipse', name=None, mode=None, feather=None, opacity=None, expansion=None, inverted=None, **spec)` | `R.OPS["M-01"]` | M-01 创建蒙版：shape 可为 rect/ellipse/polygon/star/path 或完整 spec 字典。 |
| M-02 | 编辑蒙版顶点与形状 | `mask_edit(comp, layer, mask, action='smooth', **kw)` | `R.OPS["M-02"]` | M-02 编辑蒙版顶点：add_vertex/remove_vertex/set_vertex/move_vertex/smooth/corner/transform。 |
| M-03 | 设置蒙版属性 | `mask_props(comp, layer, mask, feather=None, opacity=None, expansion=None, inverted=None, mode=None, rotoBezier=None, locked=None, name=None, color=None)` | `R.OPS["M-03"]` | M-03 设置蒙版属性（路径/反转/羽化/不透明度/扩展/模式）。 |
| M-04 | 蒙版路径动画 | `mask_animate(comp, layer, mask, keys, mode=None)` | `R.OPS["M-04"]` | M-04 蒙版路径动画：keys=[{'time':..,'shape':spec}]。 |
| M-05 | 多蒙版混合模式 | `mask_modes(comp, layer, masks=None, create=None)` | `R.OPS["M-05"]` | M-05 多蒙版混合模式：masks=[{'mask':..,'mode':'add\|subtract\|intersect\|lighten\|darken\|difference'}]。 |
| M-06 | 轨道遮罩设置 | `track_matte(comp, layer, matte=None, type='alpha')` | `R.OPS["M-06"]` | M-06 轨道遮罩：alpha/alpha_inverted/luma/luma_inverted/none。 |
| M-07 | 文字创建轮廓蒙版 | `mask_from_text(comp, text, font='yahei', size=120, x=0, y=0, align='left', layer=None, name=None, color='#FFFFFF', prefix=None, feather=None, replace_existing=False, **outline_kw)` | `R.OPS["M-07"]` | M-07 文字创建轮廓蒙版：aemask.text_outlines 取字形轮廓 → 写入 AE 蒙版。 |
| M-08 | 自动追踪生成蒙版 | `mask_from_image(comp, layer, image, x=0, y=0, scale=1.0, mode='alpha', threshold=None, invert=False, min_area=40, epsilon=1.5, blur=None, prefix=None, feather=None, replace_existing=True, **trace_kw)` | `R.OPS["M-08"]` | M-08 自动追踪生成蒙版：aemask.auto_trace 取轮廓 → 写成目标图层的蒙版。 |
| M-09 | 复制蒙版路径到属性 | `mask_to_property(comp, layer, mask, target_prop='position', target_layer=None, mode='vertex', vertex_index=0, name=None)` | `R.OPS["M-09"]` | M-09 复制蒙版路径到属性（position 或形状图层 path）。 |

## 2.6 文字（8 项）

| 编号 | 操作 | Python 入口 | 运行时 | 说明 |
| --- | --- | --- | --- | --- |
| T-01 | 创建文字图层（点/段落文本） | `text_create(comp, text, name=None, kind='point', position=None, **style)` | `R.OPS["T-01"]` | T-01 创建文字图层（kind=point/box；style 同 T-02）。 |
| T-02 | 设置字符样式 | `text_style(comp, layer, **style)` | `R.OPS["T-02"]` | T-02 设置字符样式：font/font_size/fill_color/stroke_color/stroke_width/tracking/leading/baseline_shift/... |
| T-03 | 设置段落样式 | `text_paragraph(comp, layer, justification=None, leading=None, **kw)` | `R.OPS["T-03"]` | T-03 段落样式（对齐/行距；缩进等字段 AE 脚本不可写，会在结果 unsupported 中列出）。 |
| T-04 | 创建路径文字 | `text_path(comp, layer, mask=None, shape='line', **kw)` | `R.OPS["T-04"]` | T-04 创建路径文字（新建/复用蒙版并绑定到文字路径）。 |
| T-05 | 设置路径文字属性 | `text_path_options(comp, layer, reverse=None, perpendicular=None, force_align=None, first_margin=None, last_margin=None)` | `R.OPS["T-05"]` | T-05 路径文字属性。 |
| T-06 | 添加文字动画制作器 | `text_animator(comp, layer, name=None, properties=None, keys=None, mode=None)` | `R.OPS["T-06"]` | T-06 添加文字动画制作器：properties={'position':[0,30,0],'opacity':0,...}。 |
| T-07 | 设置范围选择器与高级选项 | `text_selector(comp, layer, animator=None, start=None, end=None, offset=None, units=None, advanced=None, keys=None, mode=None)` | `R.OPS["T-07"]` | T-07 范围选择器与高级选项（start/end/offset、shape、缓和高低、随机排序）。 |
| T-08 | 应用文字动画预设 | `text_preset(comp, layer, preset='fade_in', duration=None, start=None, params=None, name=None, ease=None)` | `R.OPS["T-08"]` | T-08 应用文字动画预设（内置预设库：fade_in/typewriter/slide_in/scale_in/wave/random_fade/blur_in/...；动画器缺省语义化中文名，可用 name 覆盖）。 |

## 2.7 表达式（7 项）

| 编号 | 操作 | Python 入口 | 运行时 | 说明 |
| --- | --- | --- | --- | --- |
| E-01 | 添加/编辑/启停表达式 | `set_expression(comp, layer, prop, expression=None, enabled=None, remove=False)` | `R.OPS["E-01"]` | E-01 添加/编辑/启停/移除表达式。 |
| E-02 | 属性关联（Pick Whip） | `pick_whip(comp, layer, prop, source_layer, source_prop='position', source_comp=None, multiplier=None, offset=None)` | `R.OPS["E-02"]` | E-02 属性关联（Pick Whip）。 |
| E-03 | wiggle 随机抖动 | `expr_wiggle(comp, layer, prop, freq=2, amp=10, octaves=1, seed=None)` | `R.OPS["E-03"]` | E-03 wiggle 随机抖动。 |
| E-04 | random 随机数 | `expr_random(comp, layer, prop, min=0, max=100, seed=None, round=False, timeless=True)` | `R.OPS["E-04"]` | E-04 random 随机数。 |
| E-05 | time 时间驱动动画 | `expr_time(comp, layer, prop, mode='linear', rate=1, offset=0, base=None, amp=None, phase=None)` | `R.OPS["E-05"]` | E-05 time 时间驱动动画（linear/sine/cosine/loop）。 |
| E-06 | index 序号驱动 | `expr_index(comp, layer=None, layers=None, prop='opacity', multiplier=1, offset=0, formula=None)` | `R.OPS["E-06"]` | E-06 index 序号驱动（可对多个图层批量写入）。 |
| E-07 | 表达式控制器（滑块控制） | `add_controller(comp, layer, type='slider', name=None, value=None)`<br>`bind_controller(comp, layer, target_layer=None, target_prop=None, controller_layer=None, effect=None, param=None, multiplier=None, offset=None)` | `R.OPS["E-07"]` | E-07 在图层上添加表达式控制器（slider/angle/checkbox/color/point/layer）。 |

## 2.8 抠像与跟踪（10 项）

| 编号 | 操作 | Python 入口 | 运行时 | 说明 |
| --- | --- | --- | --- | --- |
| R-01 | Keylight 抠像取色 | `keylight_setup(comp, layer, screen_color, view=None, unpremultiply=None, tolerance=None, thin_edge=None, feather=None, keylight=None, fallback=None)` | `R.OPS["R-01"]` | R-01 抠像取色：默认直接添加内置「颜色键」(ADBE Color Key) 完成抠像（-noui 下 Keylight 1.2 渲染不生效）；传 `keylight=True` 或 `fallback=False` 时写入 Keylight 参数。 |
| R-02 | Keylight 参数修边 | `keylight_refine(comp, layer, **params)` | `R.OPS["R-02"]` | R-02 抠像修边：screen_gain/screen_balance/clip_black/clip_white/shrink_grow/softness/pre_blur/...，并同步到颜色键（容差/薄化边缘/羽化边缘）。 |
| R-03 | Keylight 溢色/颜色校正 | `keylight_despill(comp, layer, **params)` | `R.OPS["R-03"]` | R-03 溢色/颜色校正：despill_bias/alpha_bias/colour_correction/edge_correction/...（图层已有 Keylight 时写入参数）。 |
| R-04 | 内外遮罩辅助抠像 | `keylight_masks(comp, layer, inside_mask=None, outside_mask=None, inside_softness=None, outside_softness=None)` | `R.OPS["R-04"]` | R-04 Keylight 内外遮罩辅助抠像（需已有 Keylight；颜色键模式下改用图层蒙版）。 |
| R-05 | 运动跟踪（点跟踪） | `track_point(frames, x, y, **kw)` | Python(aetrack) | R-05 点跟踪（Python 侧计算，不启动 AE）：返回 [{time,x,y,score,ok}]。 |
| R-06 | 应用跟踪数据 | `apply_tracking(comp, layer, data, dims=('position',), mode='linear')` | `R.OPS["R-06"]` | R-06 把跟踪数据（[{time,x,y,rotation?,scale?}]）写成目标图层关键帧。 |
| R-07 | 稳定跟踪/变形稳定器 | `apply_stabilization(comp, layer, data, apply_to='position', rotation=True, scale=True, mode='linear')` | `R.OPS["R-07"]` | R-07 把稳定修正量写成图层变换关键帧。 |
| R-08 | 蒙版跟踪 | `apply_mask_track(comp, layer, mask, data, base_shape=None)` | `R.OPS["R-08"]` | R-08 把逐帧位移写成蒙版路径关键帧。 |
| R-09 | 人脸跟踪 | `apply_face_track(comp, layer, data, dims=('position',), base_width=None, scale_gain=None, offset_x=None, offset_y=None)` | `R.OPS["R-09"]` | R-09 应用人脸跟踪结果（位置/缩放关键帧）。 |
| R-10 | 3D 摄像机跟踪 | `apply_camera_track(comp, data, create_camera=True, attach_layer=None, null_layer=None, null_name=None, camera_name=None, camera_distance=None)` | `R.OPS["R-10"]` | R-10 把平面摄像机跟踪结果写成空对象+摄像机（并可选附着对象）。 |

## 2.9 特效与插件（10 项）

| 编号 | 操作 | Python 入口 | 运行时 | 说明 |
| --- | --- | --- | --- | --- |
| V-01 | 添加/调整效果 | `add_effect(comp, layer, effect, params=None, name=None)`<br>`set_effect(comp, layer, effect, params)`<br>`remove_effect(comp, layer, effect)`<br>`list_effects(comp, layer)` | `R.OPS["V-01"]` | V-01 添加效果（effect 可为显示名/英文名/matchName）。 |
| V-02 | 粒子发射器设置 | `particle_emitter(comp, layer, effect=None, params=None)` | `R.OPS["V-02"]` | V-02 粒子发射器（CC Particle World / CC Particle Systems II）。 |
| V-03 | 粒子属性设置 | `particle_appearance(comp, layer, effect=None, params=None)` | `R.OPS["V-03"]` | V-03 粒子属性（寿命/类型/大小/透明度/颜色）。 |
| V-04 | 粒子贴图/时间采样 | `particle_texture(comp, layer, texture_layer, time_mode=None, scatter=None, align_to_direction=None, effect=None)` | `R.OPS["V-04"]` | V-04 粒子贴图/时间采样（用图层作为粒子）。 |
| V-05 | 粒子物理/辅助系统 | `particle_physics(comp, layer, params=None, aux=None, effect=None)` | `R.OPS["V-05"]` | V-05 粒子物理/辅助系统（重力/风/阻力/反弹；aux 生成第二发射器作辅助粒子）。 |
| V-06 | Deep Glow 发光 | `deep_glow(comp, layer, radius=30, exposure=1.0, threshold=0.5, blend=None, params=None)` | `R.OPS["V-06"]` | V-06 Deep Glow 发光（有插件用插件，否则内置发光等价实现）。 |
| V-07 | CC Toner 调色 | `cc_toner(comp, layer, highlights=None, midtones=None, shadows=None, brights=None, darktones=None, tones=None, blend=None)` | `R.OPS["V-07"]` | V-07 CC Toner 调色（高光/中间调/阴影分区上色）。 |
| V-08 | VC Color Vibrance 上色 | `color_vibrance(comp, layer, vibrance=None, saturation=None, brightness=None, contrast=None, params=None)` | `R.OPS["V-08"]` | V-08 VC Color Vibrance 上色（插件缺失时用内置自然饱和度+亮度/对比度等价实现）。 |
| V-09 | 亮度键抠图 | `luma_key(comp, layer, key_type='darker', threshold=0, tolerance=0, thin_edge=None, feather=None)` | `R.OPS["V-09"]` | V-09 亮度键抠图。 |
| V-10 | 高斯模糊/填充等常用效果 | `quick_effect(comp, layer, effect='gaussian_blur', params=None)` | `R.OPS["V-10"]` | V-10 常用效果快捷：gaussian_blur/fill/tint/drop_shadow/ramp/turbulent_displace/glow/brightness_contrast/exposure/mosaic/twirl/noise/hue_saturation/curves。 |

## 2.10 渲染导出（4 项）

| 编号 | 操作 | Python 入口 | 运行时 | 说明 |
| --- | --- | --- | --- | --- |
| O-01 | 添加到渲染队列 | `render_queue_add(comp, resolution='full', quality='best', time_span=None, frame_blending=None, motion_blur=None, clear_existing=False)` | `R.OPS["O-01"]` | O-01 添加到渲染队列（可设分辨率/质量/时间段）。 |
| O-02 | 设置输出模块 | `output_module(file, template='high_quality', rq_index=None, settings=None)` | `R.OPS["O-02"]` | O-02 设置输出模块（模板 + 输出路径）。 |
| O-03 | 设置输出路径并渲染 | `render_queue_render()`<br>`render(comp, output, template='high_quality', resolution='full', time_span=None, fps=None, crf=18, preset='medium', keep_master=False, master_path=None, verify=True, timeout=None)` | `R.OPS["O-03"]` | O-03 触发渲染队列渲染（阻塞直到完成）。 |
| O-04 | 导出结果校验 | `verify_output()` | `R.OPS["O-04"]` | O-04 校验渲染队列输出文件存在性与大小（深度校验用 aecheck.verify_media）。 |

## 补充：Python 侧辅助模块（不直接对应单个操作 ID）

| 模块 | 关键函数 | 说明 |
| --- | --- | --- |
| `aebridge.py` | `run_task(task, timeout=240, work_dir=None, keep=False, exe=None)` | 启动 `AfterFX.exe -noui -r task.jsx`，拼接 `ae_runtime.jsx + AE.main(task)`，读回 `result.json` |
| `ae.py` | `AE.render(comp, output, ...)` | O-01→O-04 端到端：`.mp4` 走 ProRes 母版 + ffmpeg 转码；目录导出 PNG 序列 |
| `aecheck.py` | `verify_media / extract_frames / diff_stats / ssim / motion_series / contact_sheet / check_png_sequence / frames_to_video / concat_audio` | 渲染结果机器验证（O-04 及流程断言） |
| `aetrack.py` | `track_point / track_flow / stabilize / stabilize_correction / mask_track / detect_faces / planar_track / summarize` | R-05/R-07/R-08/R-09/R-10 的跟踪数据计算 |
| `aemask.py` | `text_outlines / auto_trace / simplify_points / resolve_font` | M-07 字形轮廓 / M-08 自动追踪轮廓（由 `AE.mask_from_text / mask_from_image` 调用） |
| `assets_ae.py` | `make_all(out_dir)` | 生成测试素材（序列/音频/视频/绿幕/跟踪/抖动/人脸/平面/形状图） |
| `flows_ae.py` | `flow_a ~ flow_f`, `run_all(which)` | 需求文档 6 条典型流程（A~F）端到端验收 |
| `smoke_ae.py` | `main(do_render=True)` | 77 项操作全量冒烟（9 组） |
