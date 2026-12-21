"""指数成分板块日更（`zsblock`）判别测试（2026-11-09）。

真实服务器版 block_zs.dat 与 tushare 当期沪深300/创业板指成分 300/300、
100/100 全同；客户端本地版只有 280/300 交集（滞后）。
"""
import pytest

from tdxlocal_core import update
from tdxlocal_core.update import load_state
from tdxlocal.pro import pro


def test_zsblock_registered_in_daily_datasets():
    assert "zsblock" in update.DATASETS


def test_zsblock_cache_and_members():
    """日更落地的服务器版缓存存在，且能解析出沪深300=300 / 创业板指=100。"""
    from pathlib import Path
    cache = Path(__file__).resolve().parents[1] / "data" / "zsblock" / "block_zs.dat"
    if not cache.is_file():
        pytest.skip("未跑过 zsblock 日更")
    try:
        members_hs300 = len(pro.index_member("沪深300"))
    except FileNotFoundError:
        pytest.skip("无通达信环境：指数成分解析需要本地客户端 hq_cache 兜底")
    st = load_state().get("zsblock", {})
    assert st.get("size") == cache.stat().st_size
    assert members_hs300 == 300
    assert len(pro.index_member("创业板指")) == 100


def test_run_daily_dataset_fail_isolated(monkeypatch):
    """zsblock 炸 ⇒ 记 FAIL 不落水位，其它数据集照跑（手册 §8 硬要求）。"""
    import datetime as dt
    from tdxlocal import pro as pro_mod

    class _FakeDate(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 11, 9, 10, 0)

    monkeypatch.setattr(update, "datetime", _FakeDate)
    monkeypatch.setattr(update, "_is_trade_day", lambda pro: True)
    monkeypatch.setattr(update, "save_state", lambda st: None)
    class _FakeSession:
        def __init__(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr(update, "_DailySession", _FakeSession)

    def _boom(pro, st, force=False, **k):
        raise RuntimeError("服务器文件不可达")

    def _ok(name):
        def _fn(pro, st, force=False, **k):
            return "ok " + name
        return _fn

    monkeypatch.setattr(update, "update_zsblock", _boom)
    monkeypatch.setattr(update, "update_gpcw", _ok("gpcw"))
    out = update.run_daily(datasets=("zsblock", "gpcw"))
    assert out["zsblock"].startswith("FAIL")
    assert out["gpcw"] == "ok gpcw"
