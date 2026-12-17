"""tests/test_aecheck.py —— 机器验证工具（ffprobe 校验 / 抽帧 / 图像指标 / 序列 / 联系表）"""
import os

import numpy as np
import pytest

import aecheck
from conftest import ASSETS


def test_find_tool_ffmpeg_ffprobe():
    assert os.path.basename(aecheck.find_tool("ffmpeg")).lower().startswith("ffmpeg")
    assert os.path.basename(aecheck.find_tool("ffprobe")).lower().startswith("ffprobe")


def test_verify_media_ok_with_expect():
    r = aecheck.verify_media(os.path.join(ASSETS, "clip.mp4"),
                             expect={"width": 320, "height": 180, "fps": 30, "codec": "h264",
                                     "min_duration": 1.4, "max_duration": 1.6, "has_audio": False})
    assert r["ok"] and r["problems"] == []
    v = r["video"]
    assert (v["width"], v["height"], v["codec"], v["nb_frames"]) == (320, 180, "h264", 45)
    assert r["duration"] == pytest.approx(1.5, abs=0.05)
    assert r["audio"] is None


def test_verify_media_reports_mismatch():
    r = aecheck.verify_media(os.path.join(ASSETS, "clip.mp4"),
                             expect={"width": 640, "height": 360, "fps": 25, "has_audio": True,
                                     "min_duration": 5})
    assert not r["ok"]
    joined = " | ".join(r["problems"])
    for key in ("宽度不符", "高度不符", "帧率不符", "缺少音频流", "时长过短"):
        assert key in joined


def test_verify_media_missing_and_empty(tmp_path):
    r = aecheck.verify_media(str(tmp_path / "nope.mp4"))
    assert not r["ok"] and "文件不存在" in r["problems"][0]
    empty = tmp_path / "empty.mp4"
    empty.write_bytes(b"")
    r = aecheck.verify_media(str(empty))
    assert not r["ok"] and "文件为空" in r["problems"][0]


def test_verify_media_audio_only():
    r = aecheck.verify_media(os.path.join(ASSETS, "tone.wav"))
    assert r["ok"] and r["video"] is None and r["audio"] is not None
    assert r["audio"]["codec"] == "pcm_s16le"
    assert r["duration"] == pytest.approx(1.5, abs=0.05)
    # 纯音频文件在要求视频规格时应报"无视频流"
    r2 = aecheck.verify_media(os.path.join(ASSETS, "tone.wav"), expect={"width": 320})
    assert not r2["ok"] and "无视频流" in r2["problems"]


def test_extract_frames_count_and_times(tmp_path):
    clip = os.path.join(ASSETS, "clip.mp4")
    fs = aecheck.extract_frames(clip, out_dir=str(tmp_path), count=3, prefix="f", scale_w=160)
    assert len(fs) == 3 and all(os.path.exists(f) for f in fs)
    img = aecheck.load_image(fs[0])
    assert img.shape == (90, 160, 3)
    fs2 = aecheck.extract_frames(clip, out_dir=str(tmp_path / "t"), times=[0.0, 0.5, 1.0], prefix="t")
    assert len(fs2) == 3
    assert os.path.basename(fs2[0]) == "t_00.png"


def test_pixel_region_diff_ssim(tmp_path):
    img = aecheck.load_image(os.path.join(ASSETS, "bg_gradient.png"))
    assert img.ndim == 3 and img.shape[2] == 3
    p = aecheck.pixel(img, 10, 10)
    assert len(p) == 3 and all(0 <= c <= 255 for c in p)
    # radius>0 时取邻域均值
    p2 = aecheck.pixel(img, 10, 10, radius=3)
    assert p2[0] == pytest.approx(float(img[7:14, 7:14, 0].mean()), abs=1.0)
    st = aecheck.region_stats(img)
    assert st["pixels"] == img.shape[0] * img.shape[1]
    box = aecheck.region_stats(img, (0, 0, 20, 10))
    assert box["pixels"] == 200
    d = aecheck.diff_stats(img, img)
    assert d["mean_abs"] == 0 and d["changed_pixels"] == 0 and d["bbox"] is None
    other = img.copy()
    other[20:100, 20:160] = 255 - other[20:100, 20:160]
    d2 = aecheck.diff_stats(img, other, thresh=8.0)
    assert d2["changed_pixels"] > 0 and d2["bbox"] is not None
    assert aecheck.ssim(img, img) == pytest.approx(1.0, abs=1e-6)
    assert aecheck.ssim(img, other) < 0.9


def test_save_and_reload_roundtrip(tmp_path):
    img = (np.arange(12 * 16 * 3, dtype=np.uint8).reshape(12, 16, 3))
    p = str(tmp_path / "x.png")
    aecheck.save_image(img, p)
    back = aecheck.load_image(p)
    assert np.array_equal(back, img)
    g = aecheck.load_image(p, gray=True)
    assert g.ndim == 2 and g.shape == (12, 16)


def test_alpha_stats_on_shape_alpha():
    img = aecheck.load_image(os.path.join(ASSETS, "shape_alpha.png"), alpha=True)
    st = aecheck.alpha_stats(img)
    assert st["has_alpha"] is True
    assert 0.05 < st["opaque_ratio"] < 0.5
    assert st["transparent_ratio"] > 0.5
    assert st["opaque_ratio"] + st["transparent_ratio"] + st["semi_ratio"] == pytest.approx(1.0, abs=1e-3)


def test_motion_series_clip():
    ms = aecheck.motion_series(os.path.join(ASSETS, "clip.mp4"), scale_w=160)
    assert len(ms) == 44                       # 45 帧 → 44 个相邻帧差
    assert ms[0]["index"] == 1
    assert all(m["mean_abs"] > 0 for m in ms)
    assert max(m["mean_abs"] for m in ms) > 5


def test_contact_sheet(tmp_path):
    fs = aecheck.extract_frames(os.path.join(ASSETS, "clip.mp4"), out_dir=str(tmp_path),
                                count=4, prefix="c", scale_w=160)
    out = str(tmp_path / "sheet.png")
    aecheck.contact_sheet(fs, out, cols=2, cell=(120, 68), labels=["a", "b", "c", "d"])
    sheet = aecheck.load_image(out)
    # 2 列 × 2 行，每格 120x68，pad=6
    assert sheet.shape[1] == 2 * (120 + 6) + 6
    assert sheet.shape[0] == 2 * (68 + 6) + 6


def test_check_png_sequence():
    r = aecheck.check_png_sequence(os.path.join(ASSETS, "seq"))
    assert r["ok"] and r["count"] == 6 and r["problems"] == []
    assert r["files"][0] == "seq_0001.png" and r["sizes"] == [(320, 180)]


def test_frames_to_video_and_concat_audio(tmp_path):
    out = str(tmp_path / "seq.mp4")
    aecheck.frames_to_video(os.path.join(ASSETS, "seq"), "seq_%04d.png", out, fps=6)
    v = aecheck.verify_media(out, expect={"width": 320, "height": 180, "fps": 6, "codec": "h264"})
    assert v["ok"] and v["video"]["nb_frames"] == 6
    assert v["duration"] == pytest.approx(1.0, abs=0.15)

    merged = str(tmp_path / "with_audio.mp4")
    aecheck.concat_audio(out, os.path.join(ASSETS, "tone.wav"), merged)
    vm = aecheck.verify_media(merged, expect={"width": 320, "height": 180, "has_audio": True})
    assert vm["ok"] and vm["audio"]["codec"] == "aac"
