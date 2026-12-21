# -*- coding: utf-8 -*-
"""test_minute_bulk.py — 分钟线批量抓取（I-12 的在线方案）全离线用例。"""
from __future__ import annotations

from pathlib import Path

import pytest

from tdxlocal_core.minute_bulk import (BulkResult, MinuteTask, bulk_download,
                                  fetch_minute, load_minute_csv)


class FakeHq:
    """假客户端：按 code 返回固定 bars，可指定某些 code 抛错。"""

    def __init__(self, bars, fail=()):
        self.bars = bars
        self.fail = set(fail)
        self.closed = 0

    def get_kline_all(self, market, code, cat, max_bars=60000):
        if code in self.fail:
            raise RuntimeError("boom")
        return self.bars.get(code, [])

    def close(self):
        self.closed += 1


def _bars(day="2026-10-28", n=3):
    out = []
    for i in range(n):
        out.append({
            "datetime": f"{day} 09:{35 + i * 5:02d}",
            "open": 10.0 + i, "high": 10.1 + i, "low": 9.9 + i,
            "close": 10.05 + i, "vol": 1000 + i, "amount": 10000.0 + i,
        })
    return out


# ── MinuteTask.parse ────────────────────────────────────────
@pytest.mark.parametrize("sym,code,market", [
    ("600000.SH", "600000", 1),
    ("sh600000", "600000", 1),
    ("000001.SZ", "000001", 0),
    ("510300.SH", "510300", 1),
])
def test_task_parse_forms(sym, code, market):
    t = MinuteTask.parse(sym)
    assert (t.code, t.market) == (code, market)


# ── fetch_minute ────────────────────────────────────────────
def test_fetch_sorts_dedups_and_skips_bad_rows():
    bars = [
        {"datetime": "2026-10-28 09:40", "open": 2, "high": 2, "low": 2, "close": 2},
        {"datetime": "2026-10-28 09:35", "open": 1, "high": 1, "low": 1, "close": 1},
        {"datetime": "2026-10-28 09:35", "open": 1, "high": 1, "low": 1, "close": 1},
        {"no_datetime": True},
    ]
    rows = fetch_minute(FakeHq({"600000": bars}), MinuteTask("600000", 1))
    assert [r[0] for r in rows] == ["2026-10-28 09:35", "2026-10-28 09:40"]
    assert rows[0][4] == 1.0


def test_fetch_rejects_unknown_freq():
    with pytest.raises(ValueError):
        fetch_minute(FakeHq({}), MinuteTask("600000", 1), freq="7min")


# ── bulk_download ───────────────────────────────────────────
def test_bulk_downloads_and_is_idempotent(tmp_path):
    bars = {"600000": _bars(), "000001": _bars("2026-10-28", 2)}
    tasks = [MinuteTask("600000", 1), MinuteTask("000001", 0)]
    res = bulk_download(tasks, freq="5min", out_dir=tmp_path, workers=2,
                        client_factory=lambda: FakeHq(bars))
    assert isinstance(res, BulkResult)
    assert (res.ok, res.failed, res.rows) == (2, 0, 5)

    p = tmp_path / "5min" / "600000.csv"
    assert p.is_file()
    assert len(load_minute_csv(p)) == 3
    assert load_minute_csv(p)[0][0] == "2026-10-28 09:35"

    # 再跑一次：不写重复行
    res2 = bulk_download(tasks, freq="5min", out_dir=tmp_path, workers=2,
                         client_factory=lambda: FakeHq(bars))
    assert res2.rows == 0
    assert len(load_minute_csv(p)) == 3


def test_bulk_isolates_failures(tmp_path):
    bars = {"600000": _bars()}
    tasks = [MinuteTask("600000", 1), MinuteTask("999999", 1)]
    res = bulk_download(tasks, freq="5min", out_dir=tmp_path, workers=1,
                        client_factory=lambda: FakeHq(bars, fail={"999999"}))
    assert res.ok == 1 and res.failed == 1
    assert "999999" in res.errors


def test_bulk_empty_tasks(tmp_path):
    res = bulk_download([], freq="5min", out_dir=tmp_path, workers=4,
                        client_factory=lambda: FakeHq({}))
    assert (res.ok, res.failed, res.rows) == (0, 0, 0)


def test_bulk_connect_failure_marks_all_failed(tmp_path):
    def boom():
        raise OSError("no route")

    res = bulk_download([MinuteTask("600000", 1)], freq="5min", out_dir=tmp_path,
                        workers=1, client_factory=boom)
    assert res.failed == 1 and "connect" in res.errors["600000"]


# ── 失败重试（2026-10-30：4/529 瞬态坏帧实证，同连接其余标的照常成功）──
class _SeqFactory:
    """按序吐客户端：第 1 条给首跑，第 2 条给重试（换新连接）。"""

    def __init__(self, clients):
        self.clients = list(clients)
        self.made = 0

    def __call__(self):
        i = min(self.made, len(self.clients) - 1)
        self.made += 1
        return self.clients[i]


def test_瞬态失败_重试换新连接自愈(tmp_path):
    """首跑 999999 坏帧失败、重试连接成功 ⇒ failed 清零、errors 清空、
    落盘幂等不重复（2026-10-30 告警根治判据）。"""
    bars = {"600000": _bars(), "999999": _bars()}
    fac = _SeqFactory([FakeHq(bars, fail={"999999"}), FakeHq(bars)])
    res = bulk_download([MinuteTask("600000", 1), MinuteTask("999999", 1)],
                        freq="5min", out_dir=tmp_path, workers=1,
                        client_factory=fac)
    assert (res.ok, res.failed, res.rows) == (2, 0, 6)
    assert res.errors == {}
    assert len(load_minute_csv(tmp_path / "5min" / "999999.csv")) == 3
    assert fac.made == 2                       # 重试确实用了新连接


def test_重试再失败_两轮痕迹都保留(tmp_path):
    bars = {"600000": _bars()}
    fac = _SeqFactory([FakeHq(bars, fail={"999999"}),
                       FakeHq(bars, fail={"999999"})])
    res = bulk_download([MinuteTask("600000", 1), MinuteTask("999999", 1)],
                        freq="5min", out_dir=tmp_path, workers=1,
                        client_factory=fac)
    assert (res.ok, res.failed) == (1, 1)
    assert "retry" in res.errors["999999"]      # 第二轮失败痕迹在场
    assert "RuntimeError" in res.errors["999999"]


def test_重试连接失败_不吞首轮错误(tmp_path):
    bars = {"600000": _bars()}
    fac = _SeqFactory([FakeHq(bars, fail={"999999"})])
    # 重试连接直接炸：工厂第二响抛 OSError
    class _Boom2(_SeqFactory):
        def __call__(self):
            if self.made >= 1:
                raise OSError("retry no route")
            return super().__call__()
    fac = _Boom2([FakeHq(bars, fail={"999999"})])
    res = bulk_download([MinuteTask("600000", 1), MinuteTask("999999", 1)],
                        freq="5min", out_dir=tmp_path, workers=1,
                        client_factory=fac)
    assert res.failed == 1
    assert "retry-connect" in res.errors["999999"]


def test_load_minute_csv_tolerates_missing_file(tmp_path):
    assert load_minute_csv(tmp_path / "nope.csv") == []
