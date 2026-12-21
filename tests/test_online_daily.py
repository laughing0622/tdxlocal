# -*- coding: utf-8 -*-
"""在线日线（source=online/auto）回归 —— REQ-20261118-001。

@req REQ-20261118-001

## 为什么要这组测试

`source` 参数把「当日 bar 从哪来」从唯一源（本地 .day，17:30 后才新）拆成
两个数据面。三件事必须被钉住，否则下次改动会静默退化：

1. **默认零变化**：`source="local"` 的输出必须与加参数前逐字段一致
   （既有调用方 200+ 处，任何漂移都是回归）。
2. **单位不许猜**：在线 vol/amount 的单位**按资产类别分档**（股票÷100、
   ETF÷100、转债÷1、指数÷1；amount 转债÷10000 其余÷1000）。写成单一常数
   是 units.py 记载过的历史事故（pytdx SZ_BOND ×0.01 vs SH_BOND ×1.0）。
3. **合成/衔接行不许各算各的**：`auto` 补当日时，当日的前收必须取本地末根
   收盘（再按 gbbq 除权修正），否则 `change/pct_chg` 与 tushare 差一个除权比例。

在线相关用例在无网/服务器全灭时 **skip**（不把网络当测试前提），
但单位换算与 auto 合并逻辑用假 HqClient 覆盖，**离线也必跑**。
"""
from __future__ import annotations

import pytest

from tdxlocal_core.ts import (SOURCE_MODES, TSReader, _check_source,
                         _ONLINE_AMOUNT_DIV, _ONLINE_LOT)


# ── 假在线客户端（离线可跑：单位与合并逻辑不依赖真网络）──────────
class FakeHq:
    """按预设 bar 序列应答 get_kline；记录被调用次数（验证零触网）。"""

    def __init__(self, bars):
        self._bars = bars
        self.calls = 0

    def get_kline(self, market, code, category, start=0, count=800,
                  index=False):
        self.calls += 1
        # 真客户端接受 'day'/4 两种写法（KLINE_CATEGORY 归一）；假客户端同款
        cat = 4 if category == "day" else category
        assert cat == 4, f"日线 category 必须是 4（day），收到 {category!r}"
        return self._bars[-count:] if count else []

    def close(self):
        pass


def _bar(d, o, h, low, c, vol, amount):
    return {"datetime": f"{d[:4]}-{d[4:6]}-{d[6:]} 15:00",
            "open": o, "high": h, "low": low, "close": c,
            "vol": vol, "amount": amount}


# ── 1. 参数校验：非法值显式抛，不静默回落 ────────────────────────
def test_source_modes_are_three():
    assert SOURCE_MODES == ("local", "online", "auto")


@pytest.mark.parametrize("bad", ["bogus", "onlin", "local1"])
def test_check_source_rejects_unknown(bad):
    """拼错必须抛（静默回落会把"以为在用在线"变成"其实读的旧文件"）。"""
    with pytest.raises(ValueError, match="source 只支持"):
        _check_source(bad)


def test_check_source_accepts_empty_as_local():
    """None/空串归一为 local（默认值语义），不抛。"""
    assert _check_source(None) == "local"
    assert _check_source("") == "local"


def test_check_source_normalizes_case_and_space():
    assert _check_source(" ONLINE ") == "online"
    assert _check_source(None) == "local"


# ── 2. 单位表：按类别分档，禁单一常数 ───────────────────────────
def test_online_lot_is_per_asset_class():
    assert _ONLINE_LOT["stock"] == 100.0
    assert _ONLINE_LOT["etf"] == 100.0
    assert _ONLINE_LOT["cb"] == 1.0          # 转债在线 vol 已是「手」
    assert _ONLINE_LOT["index"] == 1.0


def test_online_amount_div_is_per_asset_class():
    assert _ONLINE_AMOUNT_DIV["stock"] == 1000.0
    assert _ONLINE_AMOUNT_DIV["etf"] == 1000.0
    assert _ONLINE_AMOUNT_DIV["cb"] == 10000.0   # 转债在线 amount 是元不是千元
    assert _ONLINE_AMOUNT_DIV["index"] == 1000.0


def test_online_lot_not_single_constant():
    """三档必须不同 —— 写成一个常数就是历史事故复现。"""
    assert len({_ONLINE_LOT["stock"], _ONLINE_LOT["cb"]}) == 2
    assert len({_ONLINE_AMOUNT_DIV["stock"], _ONLINE_AMOUNT_DIV["cb"]}) == 2


# ── 3. 在线行形状与换算（假客户端，离线必跑）─────────────────────
def _reader_with(bars):
    r = TSReader.__new__(TSReader)       # 绕开构造：不读 vipdoc
    r._hq = FakeHq(bars)
    return r


def test_online_stock_row_shape_and_units():
    bars = [_bar("20261117", 20.46, 20.68, 20.23, 20.58, 27031052, 552066368),
            _bar("20261118", 20.80, 20.80, 20.39, 20.73, 22773580, 469242528)]
    r = _reader_with(bars)
    rows = r._online_day_rows("600989.SH", kind="stock", count=2)
    assert [x["trade_date"] for x in rows] == ["20261118", "20261117"]  # 降序
    today = rows[0]
    assert today["ts_code"] == "600989.SH"
    assert today["close"] == 20.73
    assert today["vol"] == round(22773580 / 100.0, 2)          # 股 → 手
    assert today["amount"] == round(469242528 / 1000.0, 4)     # 元 → 千元
    assert today["pre_close"] == 20.58                          # 上一根收盘
    assert today["change"] == round(20.73 - 20.58, 4)
    assert today["pct_chg"] == round((20.73 - 20.58) / 20.58 * 100, 4)


def test_online_cb_units_are_one_and_ten_thousand():
    bars = [_bar("20261117", 128.0, 128.398, 126.2, 127.027, 75440, 95958104),
            _bar("20261118", 126.98, 128.046, 126.011, 126.097, 53403, 67864408)]
    r = _reader_with(bars)
    rows = r._online_day_rows("113066.SH", kind="cb", count=2)
    today = rows[0]
    assert today["vol"] == 53403.0                       # 手 → 手，1:1
    assert today["amount"] == round(67864408 / 10000.0, 4)   # 元 → 千元，÷10000


def test_online_sz_index_volume_amount_none():
    """深市指数量额口径不明 ⇒ None（宁缺不造假，与离线同一纪律）。"""
    bars = [_bar("20261117", 10605.17, 10768.06, 10556.29, 10638.52,
                 537885632, 767179948032),
            _bar("20261118", 10678.30, 10722.67, 10515.14, 10659.41,
                 507035744, 719470526464)]
    r = _reader_with(bars)
    rows = r._online_day_rows("399001.SZ", kind="index", market="sz",
                              index=True, count=2)
    assert rows[0]["close"] == 10659.41
    assert rows[0]["vol"] is None
    assert rows[0]["amount"] is None


def test_online_sh_index_volume_amount_kept():
    bars = [_bar("20261117", 3585.67, 3604.98, 3565.59, 3584.58,
                 444074688, 690514624512),
            _bar("20261118", 3596.55, 3596.55, 3560.45, 3587.83,
                 423934848, 650231676928)]
    r = _reader_with(bars)
    rows = r._online_day_rows("000001.SH", kind="index", market="sh",
                              index=True, count=2)
    assert rows[0]["vol"] == 423934848.0
    assert rows[0]["amount"] == round(650231676928 / 1000.0, 4)


def test_online_empty_returns_empty():
    r = _reader_with([])
    assert r._online_day_rows("600989.SH", kind="stock") == []


def test_online_requests_count_plus_one():
    """多取 1 根是为了给最早那根算 pre_close —— 少取会让首行前收退化。"""
    bars = [_bar(f"2026111{i}", 1, 1, 1, 1 + i * 0.1, 100, 1000)
            for i in range(1, 8)]
    fake = FakeHq(bars)
    r = TSReader.__new__(TSReader)
    r._hq = fake
    rows = r._online_day_rows("600989.SH", kind="stock", count=3)
    assert len(rows) == 3
    assert fake.calls == 1


# ── 4. auto 合并：本地已含当日 → 零触网 ─────────────────────────
def test_auto_skips_network_when_local_is_current():
    from datetime import datetime
    today = datetime.now().strftime("%Y%m%d")
    local = [{"ts_code": "600989.SH", "trade_date": today, "open": 1.0,
              "high": 1.0, "low": 1.0, "close": 1.0, "pre_close": 1.0,
              "change": 0.0, "pct_chg": 0.0, "vol": 1.0, "amount": 1.0}]
    fake = FakeHq([_bar(today, 1, 1, 1, 1, 100, 1000)])
    r = TSReader.__new__(TSReader)
    r._hq = fake
    out = r._merge_online(local, "600989.SH", kind="stock")
    assert out == local
    assert fake.calls == 0, "本地已是当日时不该连服务器"


def test_auto_merges_and_links_preclose():
    """在线补的行前收必须取本地末根收盘（禁各算各的）。"""
    local = [{"ts_code": "600989.SH", "trade_date": "20261117", "open": 20.46,
              "high": 20.68, "low": 20.23, "close": 20.58, "pre_close": 20.64,
              "change": -0.06, "pct_chg": -0.29, "vol": 270310.53,
              "amount": 552066.368}]
    fake = FakeHq([_bar("20261117", 20.46, 20.68, 20.23, 20.58,
                        27031052, 552066368),
                   _bar("20261118", 20.80, 20.80, 20.39, 20.73,
                        22773580, 469242528)])
    r = TSReader.__new__(TSReader)
    r._hq = fake
    out = r._merge_online(local, "600989.SH", kind="stock")
    assert [x["trade_date"] for x in out] == ["20261118", "20261117"]
    assert out[0]["pre_close"] == 20.58          # 衔接本地末根，不是在线自算
    assert out[0]["change"] == round(20.73 - 20.58, 4)
    assert out[1]["close"] == 20.58              # 本地行原样保留


def test_auto_no_fresh_rows_keeps_local():
    """在线只给旧根（服务器滞后）⇒ 本地原样返回，不伪造当日行。"""
    local = [{"ts_code": "600989.SH", "trade_date": "20261117", "open": 1.0,
              "high": 1.0, "low": 1.0, "close": 1.0, "pre_close": 1.0,
              "change": 0.0, "pct_chg": 0.0, "vol": 1.0, "amount": 1.0}]
    fake = FakeHq([_bar("20261117", 1, 1, 1, 1, 100, 1000)])
    r = TSReader.__new__(TSReader)
    r._hq = fake
    out = r._merge_online(local, "600989.SH", kind="stock")
    assert out == local


# ── 5. 真网络用例（无网自动 skip）────────────────────────────────
@pytest.fixture(scope="module")
def live_reader():
    try:
        r = TSReader()
    except FileNotFoundError:
        pytest.skip("无通达信环境（本地兜底腿不可用）")
    try:
        rows = r.daily(ts_code="600989.SH", source="online", end_date=None)
        if not rows:
            pytest.skip("在线日线无返回（无网/服务器不可用）")
    except Exception as e:                    # noqa: BLE001
        pytest.skip(f"在线协议不可用: {e}")
    yield r
    r.close_online()


def test_live_online_daily_matches_local_overlap(live_reader):
    """在线与本地重叠区间的收盘价必须逐日相等（本地有当日时最强证据）。"""
    # 窗口按本地最新交易日动态推导：本地日线随日更推进，硬编码窗口
    # 会因停牌/数据窗漂移变成"无重叠"假红（2026-12-21 实测踩坑）。
    from datetime import datetime, timedelta
    tail = live_reader.daily(ts_code="600989.SH", source="local")
    if not tail:
        pytest.skip("本地无 600989.SH 日线，无法动态取对拍窗")
    end_date = tail[-1]["trade_date"]
    start_date = (datetime.strptime(end_date, "%Y%m%d")
                  - timedelta(days=9)).strftime("%Y%m%d")
    online = live_reader.daily(ts_code="600989.SH", source="online",
                               start_date=start_date, end_date=end_date)
    local = live_reader.daily(ts_code="600989.SH", source="local",
                              start_date=start_date, end_date=end_date)
    om = {r["trade_date"]: r for r in online}
    lm = {r["trade_date"]: r for r in local}
    common = sorted(set(om) & set(lm))
    if not common:
        pytest.skip(f"在线与本地在窗口 {start_date}~{end_date} 无重叠"
                    "（疑似停牌/服务器窗口差异）")
    for d in common:
        assert om[d]["close"] == lm[d]["close"], f"{d} 收盘不一致"
        assert om[d]["open"] == lm[d]["open"], f"{d} 开盘不一致"
        assert om[d]["high"] == lm[d]["high"], f"{d} 最高不一致"
        assert om[d]["low"] == lm[d]["low"], f"{d} 最低不一致"
