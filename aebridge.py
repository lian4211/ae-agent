"""aebridge.py —— AE 批处理桥（Python 侧驱动）

一次调用 = 一次 After Effects 无界面批处理：
    写 task.jsx（ae_runtime.jsx + 任务对象字面量）
    -> 启动 AfterFX.exe -noui -r task.jsx
    -> 读 result.json（结构化结果：每项操作的 ok / data / error / 耗时）

设计要点（均经实测，见 docs/ae_notes.md）：
- AE 2022/2025 的 `-noui -r` 模式会在脚本执行完后自动退出，单次启动约 6~17 秒，
  因此采用「批量脚本」模型：一次启动执行任意多条操作，而不是常驻进程。
- `-r` 传入的脚本路径与任务 JSON 中的路径尽量放在无空格临时目录；
  任务对象用 ASCII 转义（ensure_ascii）内嵌，避免 ExtendScript 编码问题。
- AfterFX.exe 正常执行脚本后退出码通常为 1，不能作为失败判据；
  以 result.json 是否产出 + 顶层 ok 字段为准。
- 支持环境变量 AE_EXE 指定 After Effects 可执行文件。
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
RUNTIME = os.path.join(HERE, "ae_runtime.jsx")

_CANDIDATES = [
    os.environ.get("AE_EXE", ""),
    r"D:\AE\Adobe After Effects 2022\Support Files\AfterFX.exe",
    r"C:\Program Files\Adobe\Adobe After Effects 2022\Support Files\AfterFX.exe",
    r"D:\AE2025\Adobe After Effects 2025\Support Files\AfterFX.exe",
    r"C:\Program Files\Adobe\Adobe After Effects 2025\Support Files\AfterFX.exe",
    r"C:\Program Files\Adobe\Adobe After Effects 2024\Support Files\AfterFX.exe",
    r"C:\Program Files\Adobe\Adobe After Effects 2023\Support Files\AfterFX.exe",
    r"C:\Program Files\Adobe\Adobe After Effects 2021\Support Files\AfterFX.exe",
    r"C:\Program Files\Adobe\Adobe After Effects 2020\Support Files\AfterFX.exe",
]


def find_ae(exe=None):
    """定位 AfterFX.exe：显式参数 > AE_EXE 环境变量 > 常见安装位置。"""
    if exe:
        if os.path.isfile(exe):
            return exe
        raise FileNotFoundError("指定的 After Effects 可执行文件不存在: %s" % exe)
    for c in _CANDIDATES:
        if c and os.path.isfile(c):
            return c
    raise FileNotFoundError(
        "未找到 AfterFX.exe。请设置环境变量 AE_EXE 指向 "
        r"<AE 安装目录>\Support Files\AfterFX.exe")


def ae_available(exe=None):
    try:
        find_ae(exe)
        return True
    except FileNotFoundError:
        return False


def kill_ae():
    """强制结束所有 AfterFX.exe 进程（仅在批处理卡死时使用）。"""
    subprocess.run(["taskkill", "/F", "/IM", "AfterFX.exe"],
                   capture_output=True, shell=False)


def _read_runtime():
    with open(RUNTIME, "r", encoding="utf-8") as f:
        return f.read()


def run_task(task, timeout=240, work_dir=None, keep=False, exe=None):
    """执行一批操作。

    task 形如:
        {"ops": [{"op": "C-01", "params": {...}}, ...],
         "open": "x.aep" | None, "save": "x.aep" | None, "new": False}
    返回 result.json 的内容（dict），并附加 `_elapsed` / `_exit` / `_work_dir`。
    """
    exe_path = find_ae(exe)
    wd = work_dir or tempfile.mkdtemp(prefix="aebridge_")
    os.makedirs(wd, exist_ok=True)
    jsx_path = os.path.join(wd, "task.jsx")
    res_path = os.path.join(wd, "result.json")
    log_path = os.path.join(wd, "ae.log")
    for p in (res_path, log_path):
        if os.path.exists(p):
            os.remove(p)

    task = dict(task)
    task["_result"] = res_path.replace("\\", "/")
    body = (_read_runtime() + "\nAE.main(" +
            json.dumps(task, ensure_ascii=True) + ");\n")
    with open(jsx_path, "w", encoding="utf-8") as f:
        f.write(body)

    t0 = time.time()
    timed_out = False
    try:
        with open(log_path, "wb") as lf:
            proc = subprocess.run([exe_path, "-noui", "-r", jsx_path],
                                  stdout=lf, stderr=subprocess.STDOUT,
                                  timeout=timeout)
        rc = proc.returncode
    except subprocess.TimeoutExpired:
        timed_out = True
        rc = None
        kill_ae()
    elapsed = time.time() - t0

    result = None
    if os.path.exists(res_path):
        try:
            with open(res_path, "r", encoding="utf-8-sig") as f:
                result = json.load(f)
        except Exception as e:  # 半截文件
            result = None
            parse_err = str(e)
    if result is None:
        tail = ""
        try:
            tail = open(log_path, "r", encoding="utf-8", errors="replace").read()[-1500:]
        except OSError:
            pass
        result = {
            "ok": False,
            "error": ("AE 批处理超时（%.0fs）" % timeout) if timed_out else
                     ("AE 未产出 result.json（exit=%s）" % rc),
            "results": [], "log_tail": tail,
        }
    result["_elapsed"] = round(elapsed, 2)
    result["_exit"] = rc
    result["_work_dir"] = wd
    if not keep:
        # 只保留失败现场便于排查；成功时清理临时目录
        if result.get("ok") and not os.environ.get("AEBRIDGE_KEEP"):
            shutil.rmtree(wd, ignore_errors=True)
            result["_work_dir"] = None
    return result


if __name__ == "__main__":
    # 自检：打印定位到的 AE 并跑一条最小操作
    print("AE exe:", find_ae())
    r = run_task({"ops": [{"op": "P-01", "params": {"action": "new"}}]}, timeout=60)
    print(json.dumps({k: v for k, v in r.items() if k != "log_tail"},
                     ensure_ascii=False, indent=2)[:1500])
