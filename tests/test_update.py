# -*- coding: utf-8 -*-
"""update.py 工作日闸与日更编排的判别测试。

背景（2026-10-28）：旧 `_is_trade_day` 用本地 vipdoc 上证日线推导日历判
"今天是否交易日"——bar 推导日历无法区分「今天休假」与「本地数据停更」，
实测交易日早盘（本地日历停在昨日）被误判非交易日 ⇒ 数据静默停摆。
修正后只按周几判，无效跑交给各数据集的幂等水位。
"""
from datetime import datetime

from tdxlocal_core import update


class _FakePro:
    """假 ProAPI（修正后 _is_trade_day 不读日历，close 供 run_daily 调用）。"""

    def trade_cal(self, **kw):
        return [{"cal_date": "20261027"}]     # 永远停在昨天（陈旧形态）

    def close(self):
        pass


def _freeze(monkeypatch, y, m, d):
    """把 update 模块名下的 datetime 换成定iday子类（datetime 本体是 C
    类型不可 patch 属性；update.py 是 `from datetime import datetime`
    ⇒ 替换模块引用即可，_today/_is_trade_day 同源受控）。"""

    class _DT(datetime):
        @classmethod
        def now(cls):
            return datetime(y, m, d)

    monkeypatch.setattr(update, "datetime", _DT)


def test_weekend_always_skips(monkeypatch):
    """周六恒 skip（触发窗之外的第一道闸）。"""
    _freeze(monkeypatch, 2026, 10, 31)        # 周六
    assert update._is_trade_day(_FakePro()) is False


def test_weekday_runs_even_when_local_calendar_stale(monkeypatch):
    """判别用例（旧实现红的场景）：周三 + 本地日历停在昨日 ⇒ 必须判交易日。

    旧实现 `any(cal_date==today)` 对陈旧日历返回 False ⇒ 「非交易日」skip
    ⇒ 数据源静默停摆；新实现工作日恒跑，无效跑由幂等水位挡住。
    """
    _freeze(monkeypatch, 2026, 10, 28)        # 周三
    assert update._is_trade_day(_FakePro()) is True


def test_run_daily_weekend_all_skip(monkeypatch):
    """周六 run_daily 四数据集全 skip，不触碰任何数据集实现。"""
    _freeze(monkeypatch, 2026, 10, 31)
    monkeypatch.setattr(update, "_DailySession", _FakePro)
    touched = []
    for name in ("update_zhb", "update_hk", "update_hk_basic", "update_gpcw"):
        monkeypatch.setattr(
            update, name,
            lambda pro, st, force=False, _n=name, **k: touched.append(_n)
            or "ok")
    out = update.run_daily()
    assert out == {d: "skip(非交易日)" for d in update.DATASETS}
    assert touched == [], "非交易日不得触碰任何数据集实现"


def test_run_daily_weekday_covers_all_datasets(monkeypatch):
    """工作日 run_daily = 四数据集一次全跑（"汇总"语义，DATASETS 序）。"""
    _freeze(monkeypatch, 2026, 10, 28)
    monkeypatch.setattr(update, "_DailySession", _FakePro)
    monkeypatch.setattr(update, "save_state", lambda st: None)  # 测试不写真水位
    seen = []

    def _mk(name, ret):
        def _fn(pro, st, force=False, **k):
            seen.append(name)
            return ret
        return _fn

    monkeypatch.setattr(update, "update_zhb", _mk("zhb", "ok x"))
    monkeypatch.setattr(update, "update_hk", _mk("hk", "ok y"))
    monkeypatch.setattr(update, "update_hk_basic", _mk("hk_basic", "ok z"))
    monkeypatch.setattr(update, "update_gpcw", _mk("gpcw", "ok w"))
    monkeypatch.setattr(update, "update_zsblock", _mk("zsblock", "ok s"))
    out = update.run_daily()
    assert seen == ["zhb", "hk", "hk_basic", "gpcw", "zsblock"], seen
    assert all(not v.startswith("FAIL") for v in out.values()), out


def test_run_daily_dataset_fail_isolated(monkeypatch):
    """单数据集炸 ⇒ 记 FAIL 不落水位，其余数据集照跑（下轮重试语义）。"""
    _freeze(monkeypatch, 2026, 10, 28)
    monkeypatch.setattr(update, "_DailySession", _FakePro)
    monkeypatch.setattr(update, "save_state", lambda st: None)
    seen = []

    def _boom(pro, st, force=False, **k):
        raise RuntimeError("网络断")

    def _ok(name):
        def _fn(pro, st, force=False, **k):
            seen.append(name)
            return "ok"
        return _fn

    monkeypatch.setattr(update, "update_zhb", _boom)
    monkeypatch.setattr(update, "update_hk", _ok("hk"))
    monkeypatch.setattr(update, "update_hk_basic", _ok("hk_basic"))
    monkeypatch.setattr(update, "update_gpcw", _ok("gpcw"))
    monkeypatch.setattr(update, "update_zsblock", _ok("zsblock"))
    out = update.run_daily()
    assert out["zhb"].startswith("FAIL:"), out
    assert seen == ["hk", "hk_basic", "gpcw", "zsblock"], "单集失败不得拖垮其余数据集"


# ── update_minute 失败明细可观测性（2026-10-30：4/529 瞬态坏帧告警查因无据）──
def test_update_minute_失败明细上结果行(monkeypatch, tmp_path):
    """failed>0 时逐标的错误必须出现在结果行——此前 errors 整个被丢弃，
    告警只有"失败=4"四个字，标的与原因无处可查（调度只收 stdout）。"""
    from tdxlocal_core import minute_bulk as mb

    res = mb.BulkResult()
    res.ok, res.failed, res.rows = 2, 2, 6
    res.errors = {"111017": "TdxWireError: bad frame",
                  "113048": "OSError: timeout"}
    monkeypatch.setattr(mb, "bulk_download",
                        lambda *a, **k: res)
    msg = update.update_minute(freq="5min",
                               symbols=["111017.SH", "113048.SH"],
                               out_dir=tmp_path)
    assert msg.startswith("FAIL")
    assert "失败=2" in msg
    assert "111017" in msg and "113048" in msg
    assert "TdxWireError" in msg and "OSError" in msg


def test_update_minute_零失败_无明细尾巴(tmp_path):
    from tdxlocal_core import minute_bulk as mb

    res = mb.BulkResult()
    res.ok, res.failed, res.rows = 2, 0, 6
    import tdxlocal_core.minute_bulk as _mb
    _mb_bulk = _mb.bulk_download
    _mb.bulk_download = lambda *a, **k: res
    try:
        msg = update.update_minute(freq="5min",
                                   symbols=["600000.SH", "000001.SZ"],
                                   out_dir=tmp_path)
    finally:
        _mb.bulk_download = _mb_bulk
    assert msg.startswith("OK")
    assert "明细" not in msg
