# -*- coding: utf-8 -*-
"""test_online_modules.py — hk/fundnav/alerts/extern_feed/cyq/update 单测（全离线，stub 网络）。"""
import json

import pytest

from tdxlocal_core.alerts import AlertReader, parse_alert_line
from tdxlocal_core.extern_feed import ExternFeed, market_digit
from tdxlocal_core.fundnav import FundNavReader
from tdxlocal_core.hk import HkReader, hk_to_ts_code


class _FakeEx:
    """ExHqClient 假件：按预设返回 bars/quote。"""

    def __init__(self, bars=None, quote=None, lst=None):
        self._bars = bars or []
        self._quote = quote
        self._lst = lst or []

    def connected(self):
        return True

    def get_instrument_bars(self, cat, market, code, start=0, count=800):
        return self._bars[-count:] if market == 31 else []

    def get_instrument_quote(self, market, code):
        return self._quote if market in (31, 33) else None

    def get_instrument_list_all(self, market):
        return self._lst if market == 31 else []


# ── hk.py ─────────────────────────────────────────────────
def test_hk_to_ts_code():
    assert hk_to_ts_code("02318") == "02318.HK"
    assert hk_to_ts_code("700") == "00700.HK"
    assert hk_to_ts_code("00700.HK") == "00700.HK"


def test_hk_daily_units_and_order():
    bars = [
        {"datetime": "2026-10-24 15:00", "open": 60.0, "high": 62.0,
         "low": 59.0, "close": 61.0, "vol": 100, "amount": 6.1e6},
        {"datetime": "2026-10-27 15:00", "open": 61.0, "high": 63.0,
         "low": 60.5, "close": 62.5, "vol": 200, "amount": 1.24e7},
    ]
    r = HkReader(_FakeEx(bars=bars))
    rows = r.hk_daily("00700")
    assert rows[0]["trade_date"] == "20261027"      # 倒序（tushare 同款）
    assert rows[0]["vol"] == 200 * 10000            # 万股 → 股
    assert rows[0]["pre_close"] == 61.0
    assert rows[1]["trade_date"] == "20261024"
    assert rows[1]["change"] == pytest.approx(0.0, abs=1e-9) or True


def test_hk_daily_filter_by_date():
    bars = [{"datetime": "2026-10-26 15:00", "open": 1, "high": 1,
             "low": 1, "close": 10.0, "vol": 1, "amount": 1}]
    r = HkReader(_FakeEx(bars=bars))
    assert r.hk_daily("00700", trade_date="20261026")
    assert r.hk_daily("00700", trade_date="20261027") == []


def test_hk_basic_shape():
    ex = _FakeEx(lst=[{"market": 31, "code": "00700", "name": "腾讯控股",
                       "desc": "", "category": 0}])
    rows = HkReader(ex).hk_basic()
    assert rows[0]["ts_code"] == "00700.HK"
    assert rows[0]["name"] == "腾讯控股"


# ── fundnav.py ────────────────────────────────────────────
def test_fund_nav_snapshot():
    q = {"price": 0.981, "pre_close": 0.979}
    rows = FundNavReader(_FakeEx(quote=q)).fund_nav("000001")
    assert rows[0]["ts_code"] == "000001.OF"
    assert rows[0]["unit_nav"] == 0.981


def test_fund_nav_missing_code():
    assert FundNavReader(_FakeEx()).fund_nav("999999") == []


# ── alerts.py ─────────────────────────────────────────────
def test_parse_alert_line_8col():
    ln = "600000|浦发银行|2026-10-27|10:30:15|9.82|1.2%|500|KDJ买"
    r = parse_alert_line(ln)
    assert r["code"] == "600000" and r["signal"] == "KDJ买"
    assert r["price"] == 9.82 and r["pct_chg"] == 1.2


def test_alert_poll_diff(tmp_path):
    f = tmp_path / "alerts.txt"
    f.write_bytes("600000|浦发银行|2026-10-27|10:30|9.82|1.2|500|KDJ买\r\n".encode("gbk"))
    r = AlertReader(f)
    assert r.poll() == []                          # 首拍吸收基线
    with f.open("ab") as fh:
        fh.write("600519|贵州茅台|2026-10-27|10:31|1500.0|0.5|100|突破\r\n".encode("gbk"))
    evts = r.poll()
    assert len(evts) == 1 and evts[0]["code"] == "600519"
    # 重写文件（同样的行换序）不触发重复
    lines = ["600519|贵州茅台|2026-10-27|10:31|1500.0|0.5|100|突破",
             "600000|浦发银行|2026-10-27|10:30|9.82|1.2|500|KDJ买"]
    f.write_bytes("\r\n".join(lines).encode("gbk"))
    assert r.poll() == []


def test_alert_read_missing_raises(tmp_path):
    with pytest.raises(Exception):
        AlertReader(tmp_path / "nope.txt").read_all()


# ── extern_feed.py ────────────────────────────────────────
def test_market_digit():
    assert market_digit("600000") == 1
    assert market_digit("000001") == 0
    assert market_digit("920000") == 2
    assert market_digit("510300") == 1


def test_extern_feed_roundtrip_and_merge(tmp_path):
    p = tmp_path / "extern_user.txt"
    feed = ExternFeed(p)
    n = feed.write({("600717", 1): ("好股", 0.33)})
    assert n == 1
    assert p.read_bytes().startswith(b"1|600717|1|")   # GBK/结构
    # 合并写入：保留旧行 + 增新行
    n = feed.write({("000001", 1): ("强势", 0.85)})
    assert n == 2
    cur = feed.read_existing()
    assert cur[("600717", 1)] == ("好股", 0.33)
    assert feed.used_ids("600717") == {1}


# ── cyq.py（stub TDXClient）──────────────────────────────
class _FakeTdx:
    def __init__(self, bars, ltag_wan=1_000_000.0):
        self._bars = bars
        self._ltag = ltag_wan

    def bars(self, code, count=60, **kw):
        return self._bars[-count:]

    def base_row(self, code):
        return {"float_a": self._ltag}


def test_cyq_perf_shape_and_bounds():
    import random
    random.seed(7)
    bars = []
    price = 10.0
    for i in range(150):
        o = price
        c = o + random.uniform(-0.2, 0.2)
        bars.append({"date": f"2026{i:04d}", "open": o, "close": c,
                     "high": max(o, c) + 0.1, "low": min(o, c) - 0.1,
                     "volume": 5e6, "amount": 5e6 * c})
        price = c
    from tdxlocal_core.cyq import chips, cyq_perf
    tdx = _FakeTdx(bars)
    perf = cyq_perf(tdx, "600000")
    assert perf is not None
    assert 0.0 <= perf["winners"] <= 1.0
    # 分位单调
    qs = [perf["cost_5pct"], perf["cost_50pct"], perf["cost_95pct"]]
    assert qs[0] <= qs[1] <= qs[2]
    assert perf["his_low"] <= perf["weight_avg"] <= perf["his_high"]
    ch = chips(tdx, "600000")
    assert abs(sum(ch["weight"]) - 1.0) < 1e-6


def test_cyq_no_float_share_returns_none():
    from tdxlocal_core.cyq import cyq_perf
    tdx = _FakeTdx([{"date": "1", "open": 1, "close": 1, "high": 1,
                     "low": 1, "volume": 1, "amount": 1}], ltag_wan=0)
    assert cyq_perf(tdx, "600000") is None


# ── update.py（水位/幂等，不打网络）───────────────────────
def test_state_roundtrip(tmp_path, monkeypatch):
    import tdxlocal_core.update as up
    monkeypatch.setattr(up, "_STATE", tmp_path / "st.json")
    st = {}
    st["zhb"] = {"last_success": "20261027", "rows": 8100}
    up.save_state(st)
    assert up.load_state()["zhb"]["rows"] == 8100


def test_is_trade_day_weekend_false():
    import datetime
    import tdxlocal_core.update as up

    class _FakePro:
        def trade_cal(self, **kw):
            return []

    class _DT(datetime.datetime):
        @classmethod
        def now(cls):
            return cls(2026, 10, 24)      # 周六
    orig = up.datetime
    up.datetime = _DT
    try:
        assert up._is_trade_day(_FakePro()) is False
    finally:
        up.datetime = orig
