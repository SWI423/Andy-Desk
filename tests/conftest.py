"""
测试全局约定
- 单测跑的是“受信任自动化”通道，审计里 decision=auto，不会卡在人工确认
- 想验证“没有确认通道就拒绝”的测试，自己在用例里清掉 auto 并 monkeypatch APPROVAL_MODE
"""

import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# 进程启动前就写死，避免 config 在导入时读到 ask
os.environ.setdefault("ANDY_APPROVAL_MODE", "auto")


@pytest.fixture(autouse=True)
def _trusted_approval():
    from core import permissions
    permissions.set_auto("pytest")
    yield
    permissions.clear_auto()
    permissions.clear_confirm()
