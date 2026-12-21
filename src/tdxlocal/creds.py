"""creds.py — 令牌读取（注册表优先 → 环境回退）。

`os.environ` 是进程创建时的快照：注册表有值但环境没有是常态。
本模块直接读注册表兜底，两处任一命中即用。

**日志只报长度，绝不回显明文。**
"""
from __future__ import annotations

import os

_TOKEN_KEYS = ("TDXLOCAL_TUSHARE_TOKEN", "TUSHARE_TOKEN")


def _from_registry(name: str) -> str:
    try:
        import winreg
    except ImportError:
        return ""
    for hive, path in (
        (winreg.HKEY_CURRENT_USER, r"Environment"),
        (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
    ):
        try:
            with winreg.OpenKey(hive, path) as k:
                val, _ = winreg.QueryValueEx(k, name)
                if val:
                    return str(val).strip()
        except OSError:
            continue
    return ""


def get_tushare_token(*, verbose: bool = False) -> str:
    """返回 tushare 令牌；两处都缺则返回空串（调用方自行 fail-loud）。"""
    for key in _TOKEN_KEYS:
        env = os.environ.get(key, "").strip()
        reg = _from_registry(key)
        if reg:
            if verbose:
                src = "注册表" if reg == env else "注册表(与环境不一致)"
                print(f"  [creds] {key} = {src}, len={len(reg)}")
            return reg
        if env:
            if verbose:
                print(f"  [creds] {key} = 环境, len={len(env)}")
            return env
    if verbose:
        print("  [creds] 令牌缺失（注册表与环境均无）")
    return ""
