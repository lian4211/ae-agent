"""tests/conftest.py —— 把项目根目录加入 sys.path，测试无需安装包即可 import 各模块。"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

ASSETS = os.path.join(ROOT, "assets")
