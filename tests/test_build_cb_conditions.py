# -*- coding: utf-8 -*-
"""C1 失败测试：gbbq 游标卡死（2018 前除权事件吞掉后续机械调整）。

语义澄清（检视时确认）：
  cb_share 锚点 convert_price = 公告时点的权威值（含除权后的价格）。
  机械重建只服务于「两个锚点之间」的除权：锚点后无新公告时，
  后续除权必须机械调整，否则 conv_price 停留在除权前。
"""
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT / "scripts"))

import pandas as pd  # noqa: E402

import build_cb_conditions as bcc  # noqa: E402
import pytest  # noqa: E402


def _patch(monkeypatch, events, share_rows, days):
    monkeypatch.setattr(bcc, "_trading_days", lambda d0, d1: days)
    monkeypatch.setattr(bcc, "fetch_gbbq_events", lambda code: events)
    monkeypatch.setattr(bcc, "fetch_cb_share",
                        lambda ts_code, d0, d1: pd.DataFrame(share_rows))


def test_gbbq_cursor_advances_past_pre_window_events(monkeypatch):
    """2018 前的除权不得卡死游标：最后锚点 2024-06-10 之后 06-17 除权，
    期望 06-17 起 conv_price 机械调整 10.0 → (10-1.0)/1 = 9.0（每股现金 1.0 元）。
    bug 行为：游标卡在 2017 事件（== 匹配永不命中），conv_price 停 10.0。
    """
    events = pd.DataFrame([
        {"date": 20170615, "cash": 0.5, "song": 0.0, "pei": 0.0, "pei_price": 0.0},
        {"date": 20240617, "cash": 1.0, "song": 0.0, "pei": 0.0, "pei_price": 0.0},
    ])
    share = [
        {"publish_date": "20180102", "convert_price": 10.0,
         "issue_size": 1e9, "convert_val": 0.0},
        {"publish_date": "20240610", "convert_price": 10.0,
         "issue_size": 1e9, "convert_val": 0.0},
    ]
    _patch(monkeypatch, events, share,
           ["20180102", "20180103", "20240610", "20240617", "20240618"])

    o = bcc.synth("000001", "000001.SZ", "20180101", "20261022")
    ex_day = o.loc[pd.Timestamp("2024-06-17")]
    assert ex_day["conv_price"] == pytest.approx(9.0, abs=1e-6), \
        f"锚点间除权机械调整未生效: {ex_day['conv_price']} (期望 9.0)"


def test_gbbq_cursor_handles_same_day_double_events(monkeypatch):
    """同日两条除权事件都必须消费（旧 if 只吃一条且卡死游标）。"""
    events = pd.DataFrame([
        {"date": 20240617, "cash": 1.0, "song": 0.0, "pei": 0.0, "pei_price": 0.0},
        {"date": 20240617, "cash": 0.5, "song": 0.0, "pei": 0.0, "pei_price": 0.0},
    ])
    share = [
        {"publish_date": "20240610", "convert_price": 10.0,
         "issue_size": 1e9, "convert_val": 0.0},
    ]
    _patch(monkeypatch, events, share, ["20240610", "20240617", "20240618"])

    o = bcc.synth("000001", "000001.SZ", "20240101", "20261022")
    ex_day = o.loc[pd.Timestamp("2024-06-17")]
    # 两次除息先后生效：10→9.0（除1.0）→8.5（除0.5）
    assert ex_day["conv_price"] == pytest.approx(8.5, abs=1e-6), \
        f"同日双事件只消费了一条: {ex_day['conv_price']} (期望 8.5)"
