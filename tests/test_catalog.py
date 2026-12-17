"""tests/test_catalog.py —— 操作目录 77 项完整性：Python API / JSX 运行时双向覆盖（不启动 AE）"""
import os
import re

import pytest

import ae

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 需求文档 2.1~2.10 的 77 项操作 → 对应的 Python 入口（方法名或模块函数名）
API_MAP = {
    "P-01": ["new_project"], "P-02": ["import_footage"], "P-03": ["import_sequence"],
    "P-04": ["interpret_footage", "replace_footage"], "P-05": ["organize_items"],
    "P-06": ["save_project"],
    "C-01": ["new_comp"], "C-02": ["comp_from_footage"], "C-03": ["add_to_timeline"],
    "C-04": ["set_work_area"], "C-05": ["preview_control"], "C-06": ["preview_display"],
    "L-01": ["add_layer", "add_solid", "add_text_layer", "add_shape_layer", "add_null",
             "add_adjustment_layer", "add_camera", "add_light"],
    "L-02": ["transform_layer"], "L-03": ["set_layer_props"], "L-04": ["layer_timing"],
    "L-05": ["edit_layer"], "L-06": ["layer_switches"], "L-07": ["layer_time_props"],
    "L-08": ["parent_layer"],
    "K-01": ["add_keyframe", "add_keyframes", "remove_keyframe", "clear_keyframes"],
    "K-02": ["modify_keyframe"], "K-03": ["navigate_keyframe"], "K-04": ["keyframe_ease"],
    "K-05": ["keyframe_curve"], "K-06": ["motion_sketch"], "K-07": ["smooth_path"],
    "K-08": ["auto_orient"], "K-09": ["motion_blur"],
    "M-01": ["mask_create"], "M-02": ["mask_edit"], "M-03": ["mask_props"],
    "M-04": ["mask_animate"], "M-05": ["mask_modes"], "M-06": ["track_matte"],
    "M-07": ["mask_from_text"], "M-08": ["mask_from_image"], "M-09": ["mask_to_property"],
    "T-01": ["text_create"], "T-02": ["text_style"], "T-03": ["text_paragraph"],
    "T-04": ["text_path"], "T-05": ["text_path_options"], "T-06": ["text_animator"],
    "T-07": ["text_selector"], "T-08": ["text_preset"],
    "E-01": ["set_expression"], "E-02": ["pick_whip"], "E-03": ["expr_wiggle"],
    "E-04": ["expr_random"], "E-05": ["expr_time"], "E-06": ["expr_index"],
    "E-07": ["add_controller", "bind_controller"],
    "R-01": ["keylight_setup"], "R-02": ["keylight_refine"], "R-03": ["keylight_despill"],
    "R-04": ["keylight_masks"], "R-05": ["track_point"], "R-06": ["apply_tracking"],
    "R-07": ["apply_stabilization"], "R-08": ["apply_mask_track"], "R-09": ["apply_face_track"],
    "R-10": ["apply_camera_track"],
    "V-01": ["add_effect", "set_effect", "remove_effect", "list_effects"],
    "V-02": ["particle_emitter"], "V-03": ["particle_appearance"], "V-04": ["particle_texture"],
    "V-05": ["particle_physics"], "V-06": ["deep_glow"], "V-07": ["cc_toner"],
    "V-08": ["color_vibrance"], "V-09": ["luma_key"], "V-10": ["quick_effect"],
    "O-01": ["render_queue_add"], "O-02": ["output_module"], "O-03": ["render_queue_render", "render"],
    "O-04": ["verify_output"],
}


def test_catalog_has_77_ops_in_10_groups():
    assert len(ae.OP_CATALOG) == 77
    groups = {}
    for op, (group, title) in ae.OP_CATALOG.items():
        assert re.match(r"^[PCLKMTREVO]-\d\d$", op), op
        assert title and isinstance(title, str)
        groups.setdefault(group, []).append(op)
    assert len(groups) == 10
    expect_counts = {"2.1": 6, "2.2": 6, "2.3": 8, "2.4": 9, "2.5": 9, "2.6": 8,
                     "2.7": 7, "2.8": 10, "2.9": 10, "2.10": 4}
    got_counts = {g.split()[0]: len(v) for g, v in groups.items()}
    assert got_counts == expect_counts
    # 每组的编号必须连续从 01 开始
    for g, ops in groups.items():
        prefix = ops[0].split("-")[0]
        nums = sorted(int(o.split("-")[1]) for o in ops)
        assert nums == list(range(1, len(ops) + 1)), (g, nums)


def test_every_op_has_python_entry():
    missing = []
    for op in ae.OP_CATALOG:
        names = API_MAP.get(op)
        if not names:
            missing.append((op, "未登记入口"))
            continue
        for n in names:
            if not hasattr(ae, n) and not hasattr(ae.AE, n):
                missing.append((op, n))
    assert not missing, missing
    assert set(API_MAP) == set(ae.OP_CATALOG)


def test_every_op_implemented_in_jsx_runtime():
    """76 项在 AE 运行时执行；R-05 点跟踪由 Python 侧 aetrack 计算（结果再交 R-06 写入 AE）。"""
    src = open(os.path.join(ROOT, "ae_runtime.jsx"), encoding="utf-8").read()
    ops = set(re.findall(r'R\.OPS\["([A-Z]-\d\d)"\]\s*=\s*function', src))
    expected = set(ae.OP_CATALOG) - {"R-05"}
    assert ops == expected, {"missing": sorted(expected - ops), "extra": sorted(ops - expected)}
    assert "R.main" in src and "R.runOp" in src
    assert hasattr(ae, "track_point")


def test_jsx_ops_dispatch_has_all():
    """Python 侧 _do 发出的 op 必须都在 JSX OPS 里注册（R-05 为纯 Python 例外）。"""
    src = open(os.path.join(ROOT, "ae.py"), encoding="utf-8").read()
    used = set(re.findall(r'_do\(\s*"([A-Z]-\d\d)"', src))
    assert used <= set(ae.OP_CATALOG)
    assert set(ae.OP_CATALOG) - used <= {"M-07", "M-08", "R-05"}


def test_runtime_has_no_automation_trace_defaults():
    """运行时默认命名/表达式不得暴露自动化痕迹（内置抠像回退、预设 xxx、*1+0 等）。"""
    src = open(os.path.join(ROOT, "ae_runtime.jsx"), encoding="utf-8").read()
    for bad in ("内置抠像回退", "KEY_FALLBACK_NAME", '"预设 " +', '"字形"', '"自动追踪"',
                '"index * " + mul + " + " + off', '" * " + mul + " + " + off'):
        assert bad not in src, bad
    assert 'var KEY_NAME = "颜色键"' in src
    assert "PRESET_ANIM_NAMES" in src


def test_flow_scripts_use_semantic_names():
    """交付流程脚本（flow A~F）使用作品语义命名，而不是测试代号。"""
    src = open(os.path.join(ROOT, "flows_ae.py"), encoding="utf-8").read()
    for bad in ("FlowA", "FlowB", "FlowC", "FlowD", "AuxEmitter", "AE-Agent 基础成片",
                '"tex"', '"Emit"', '"Particles"', '"Marker"', '"Badge"', '"Iris"'):
        assert bad not in src, bad
