# -*- coding: utf-8 -*-
"""test_alert_file.py — 通达信条件预警 txt 读取（I-13）。

刻意覆盖 tdxtrader 的三个已知坑：
1. 名称含空格（通达信用空格补齐列宽）；
2. 文件被重写/截断（行号差集会漏信号或重放）；
3. 末尾半行（读到半行会解析出脏事件）。
"""
from __future__ import annotations

from pathlib import Path

from tdxlocal_core.alert_file import AlertFileTail, parse_alert_line, read_alerts


# ── 解析 ─────────────────────────────────────────────────────
def test_parse_basic_line():
    ev = parse_alert_line(
        "600000 浦发银行 2024-12-03 10:30:00 7.55 1.20 12345678 KDJ买入条件选股")
    assert ev is not None
    assert (ev.code, ev.name) == ("600000", "浦发银行")
    assert (ev.date, ev.time) == ("2024-12-03", "10:30:00")
    assert ev.price == 7.55
    assert ev.rate == 1.20
    assert ev.value == 12_345_678.0
    assert ev.sign == "KDJ买入条件选股"


def test_parse_name_with_inner_spaces():
    """通达信把名称补空格对齐 —— 空格应归到名称，而不是把列切错。"""
    ev = parse_alert_line("000063 中 兴 通 讯 2024-12-03 10:30:01 33.10 2.5 100 买")
    assert ev is not None
    assert ev.code == "000063"
    assert ev.name == "中 兴 通 讯"
    assert ev.sign == "买"
    assert ev.price == 33.10


def test_parse_rejects_bad_lines_without_raising():
    assert parse_alert_line("") is None
    assert parse_alert_line("   ") is None
    assert parse_alert_line("600000 浦发银行 只有三列") is None
    # 价格不是数字
    assert parse_alert_line("600000 浦发银行 2024-12-03 10:30:00 abc 1.2 3 买") is None


def test_read_alerts_skips_bad_lines(tmp_path):
    p = tmp_path / "sign.txt"
    p.write_bytes(
        b"600000 A 2024-12-03 10:30:00 7.55 1.2 100 buy\n"
        b"bad line\n"
        b"600001 B 2024-12-03 10:31:00 8.00 1.0 200 sell\n")
    rows = read_alerts(p)
    assert [r.code for r in rows] == ["600000", "600001"]
    assert [r.sign for r in rows] == ["buy", "sell"]


# ── 增量游标 ─────────────────────────────────────────────────
def test_tail_returns_only_new_complete_lines(tmp_path):
    p = tmp_path / "sign.txt"
    p.write_bytes(b"")
    tail = AlertFileTail(p)
    assert tail.poll() == []

    p.write_bytes(b"600000 A 2024-12-03 10:30:00 7.55 1.2 100 buy\n")
    ev = tail.poll()
    assert len(ev) == 1 and ev[0].sign == "buy"
    assert tail.poll() == []                      # 没有新行

    # 追加半行（无换行）⇒ 不消费
    with p.open("ab") as fh:
        fh.write(b"600001 B 2024-12-03 10:31:00 8.0 1.0 200 sell")
    assert tail.poll() == []

    # 补齐换行 ⇒ 才消费
    with p.open("ab") as fh:
        fh.write(b"\n")
    ev = tail.poll()
    assert len(ev) == 1 and ev[0].code == "600001"


def test_tail_resets_when_file_rewritten(tmp_path):
    """文件变小 = 被重写 ⇒ 重置游标，不能按旧偏移继续读。"""
    p = tmp_path / "sign.txt"
    p.write_bytes(b"600000 A 2024-12-03 10:30:00 7.55 1.2 100 buy\n"
                  b"600001 B 2024-12-03 10:31:00 8.00 1.0 200 sell\n")
    tail = AlertFileTail(p)
    assert len(tail.poll()) == 2

    p.write_bytes(b"600002 C 2024-12-03 10:32:00 9.00 1.0 300 add\n")
    ev = tail.poll()
    assert [e.code for e in ev] == ["600002"]


def test_tail_seek_restores_offset(tmp_path):
    p = tmp_path / "sign.txt"
    p.write_bytes(b"600000 A 2024-12-03 10:30:00 7.55 1.2 100 buy\n")
    t1 = AlertFileTail(p)
    assert len(t1.poll()) == 1
    saved = t1.offset
    assert saved > 0

    # 模拟进程重启：新实例 + seek 到旧游标
    with p.open("ab") as fh:
        fh.write(b"600001 B 2024-12-03 10:31:00 8.0 1.0 200 sell\n")
    t2 = AlertFileTail(p)
    t2.seek(saved)
    ev = t2.poll()
    assert [e.code for e in ev] == ["600001"]


def test_missing_file_is_not_an_error(tmp_path):
    tail = AlertFileTail(tmp_path / "nope.txt")
    assert tail.poll() == []
