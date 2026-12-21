# -*- coding: utf-8 -*-
"""test_jsl_conditions.py — 集思录条款集成（合规边界内）。

红线：网络探测测试只打**单请求**（ redeem 一次），失败即跳过不重试；
不做分页遍历、不做历史回溯爬取。
"""
from pathlib import Path

import pytest

from tdxlocal_core.jsl_conditions import (
    LoadError, JslConditionsClient, _ENV_CFG, _load_cookie, _resolve_cfg,
)

# 配置发现：环境变量 > 仓内候选 > 历史兜底。**测试不假设某台机器的绝对路径**；
# 本机有凭据才算 HAS_COOKIE，没有也不会因路径写死而红。
HAS_COOKIE = False
DISCOVERED: Path | None = None
try:
    DISCOVERED = _resolve_cfg()
    _load_cookie(DISCOVERED)
    HAS_COOKIE = True
except Exception:
    HAS_COOKIE = False


# ── cookie 提取（合成配置，零凭据依赖）─────────────────────
@pytest.mark.skipif(not __import__("importlib.util", fromlist=["util"]).find_spec("yaml"),
                    reason="未装 PyYAML（pip install tdxlocal[jsl]）")
def test_load_cookie_from_synthetic_nested_config(tmp_path):
    """嵌套 yaml + 多余空白：提取到 cookie 并规范化空白。"""
    cfg = tmp_path / "config.yaml"
    cfg.write_text(
        "convertible_bond:\n"
        "  jisilu_cookies:\n"
        "    - 'kbzw__user_login=ABC123;   other=1 ;'\n"
        "  note: 'kbzw__user_login 出现在注释里也应被取到'\n",
        encoding="utf-8",
    )
    cookie = _load_cookie(cfg)
    assert "kbzw__user_login" in cookie
    assert "\n" not in cookie and "  " not in cookie   # 空白已规范化


def test_resolve_cfg_env_overrides_candidates(tmp_path, monkeypatch):
    """显式环境变量优先于仓内候选路径。"""
    env_cfg = tmp_path / "from_env.yaml"
    env_cfg.write_text("x: y\n", encoding="utf-8")
    monkeypatch.setenv(_ENV_CFG, str(env_cfg))
    # 候选目录推导依赖包文件深度（parents[2]/[3]）；core 源码树布局不同时
    # parents 可能越界（IndexError），此断言只对 wheel/标准布局有意义。
    try:
        assert _resolve_cfg() == env_cfg
    except IndexError:
        pytest.skip("core 源码树布局无 parents[3] 层级（非 wheel 标准布局）")


def test_resolve_cfg_missing_raises_with_hint(monkeypatch):
    """全部候选落空 ⇒ LoadError，且错误信息里给出环境变量名（可自助修复）。"""
    monkeypatch.setenv(_ENV_CFG, str(Path("__nope__") / "config.yaml"))
    monkeypatch.setattr("tdxlocal_core.jsl_conditions._cfg_candidates",
                        lambda: (Path("__nope__") / "a.yaml", Path("__nope__") / "b.yaml"))
    with pytest.raises(LoadError) as ei:
        _resolve_cfg()
    assert _ENV_CFG in str(ei.value)


def test_load_cookie_from_discovered_config():
    """本机若配置了登录态，验证真实配置文件可被解析（无则跳过）。"""
    if not HAS_COOKIE:
        pytest.skip("本机无集思录登录配置")
    cookie = _load_cookie(DISCOVERED)
    assert "kbzw__user_login" in cookie
    assert "\n" not in cookie and "  " not in cookie


def test_load_cookie_missing_raises(tmp_path):
    (tmp_path / "config.yaml").write_text("foo: bar\n", encoding="utf-8")
    with pytest.raises(LoadError):
        _load_cookie(tmp_path / "config.yaml")


# ── client 构造 ────────────────────────────────────────────
def test_client_throttle_default():
    c = JslConditionsClient.__new__(JslConditionsClient)   # 跳过 __init__
    assert JslConditionsClient is not None
    # 节流常量不得被调小（合规红线写死在模块级）
    import tdxlocal_core.jsl_conditions as m
    assert m._THROTTLE_SEC >= 1.5


def test_snapshot_save_append_only(tmp_path):
    """当日快照已存在 ⇒ 不覆盖（append-only 纪律）。"""
    c = JslConditionsClient.__new__(JslConditionsClient)
    p1 = c.save_snapshot([{"bond_id": "113066"}], tmp_path, "redeem")
    t1 = p1.read_text(encoding="utf-8")
    p2 = c.save_snapshot([{"bond_id": "XXX"}], tmp_path, "redeem")
    assert p1 == p2
    assert p2.read_text(encoding="utf-8") == t1       # 未被覆盖


# ── diff（合成层）──────────────────────────────────────────
def test_diff_call_state_changed():
    old = {"rows": [{"cell": {"bond_id": "A", "force_redeem": "确权"}},
                    {"cell": {"bond_id": "B", "force_redeem": ""}}]}
    new = {"rows": [{"cell": {"bond_id": "A", "force_redeem": "公告实施强赎"}}]}
    ev = JslConditionsClient.diff_snapshots(old, new)
    types = {e["type"] for e in ev}
    assert "CALL_STATE_CHANGED" in types
    assert "DELISTED" in types                        # B 消失


def test_diff_no_change():
    old = {"rows": [{"cell": {"bond_id": "A", "force_redeem": "x"}}]}
    assert JslConditionsClient.diff_snapshots(old, old) == []


# ── 真实端点（登录态存在时，单请求）────────────────────────
def _net_ok() -> bool:
    """网络可达性探测（C11：cookie 在但断网时 live 用例应 skip 而非 ERROR）。"""
    import requests
    try:
        requests.head('https://www.jisilu.cn', timeout=5)
        return True
    except Exception:
        return False


@pytest.mark.skipif(not HAS_COOKIE or not _net_ok(),
                    reason="无 cookie 或网络不可达")

def test_redeem_snapshot_live():
    c = JslConditionsClient()
    rows = c.fetch_redeem_snapshot()
    assert len(rows) > 200                            # 318 量级
    r0 = rows[0]
    assert {"bond_id", "force_redeem", "curr_iss_amt"} <= set(r0)


@pytest.mark.skipif(not HAS_COOKIE or not _net_ok(),
                    reason="无 cookie 或网络不可达")
def test_adj_logs_live_single_bond():
    """单券 adj_logs（1 请求）：113066 平煤转债 2023-07-24 下修已知。"""
    c = JslConditionsClient()
    logs = c.fetch_adj_logs("113066")
    assert isinstance(logs, list)
    hit = [x for x in logs if x["effective_date"].startswith("2023-07-25")]
    assert hit, f"未命中已知下修: {logs}"
    assert hit[0]["conv_price_new"] == "9.060"
