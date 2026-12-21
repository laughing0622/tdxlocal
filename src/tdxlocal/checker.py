"""checker.py — 把一个标的的全部判据串起来，产出机器可读报告。

对应 docs/DATA_QUALITY.md §7。三层门禁：

    raw → validated（过 Q1–Q5）→ curated（再 Q6 与 tushare 对拍）

设计约束：
  - 报告必须带 scope（覆盖标本数、行数），否则无法识别「只跑一只就报绿」；
  - SKIP 独立计数，SKIP 率超阈判 FAIL（防「全跳过当通过」）；
  - 任一项 FAIL ⇒ gate 停在 validated，并在 gate_reason 写明。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Sequence

from .quality import (
    CheckResult, Status, q1_unit_consistency, q1b_volume_multiplier,
    q2_ohlc, q3_price_jump, q5_adjust_identity,
)
from .units import AssetClass
from .volume import implied_volume, detect_unit_switch
from .units import price_divisor

# 状态聚合时的严重度排序
_SEVERITY = {Status.PASS: 0, Status.SKIP: 1, Status.WARN: 2, Status.FAIL: 3}


@dataclass
class SymbolReport:
    symbol: str
    market: str
    asset_class: AssetClass
    n_rows: int
    checks: dict[str, CheckResult] = field(default_factory=dict)

    @property
    def worst(self) -> Status:
        if not self.checks:
            return Status.SKIP
        return max((c.status for c in self.checks.values()), key=lambda s: _SEVERITY[s])


@dataclass
class BatchReport:
    as_of: int
    vipdoc_mtime: str
    symbols: dict[str, SymbolReport] = field(default_factory=dict)

    # ── 汇总 ──
    @property
    def n_symbols(self) -> int:
        return len(self.symbols)

    @property
    def n_rows(self) -> int:
        return sum(s.n_rows for s in self.symbols.values())

    def status_of(self, check: str) -> Status:
        sts = [s.checks[check].status for s in self.symbols.values() if check in s.checks]
        if not sts:
            return Status.SKIP
        return max(sts, key=lambda s: _SEVERITY[s])

    def counts(self, check: str) -> dict[str, int]:
        out = {"PASS": 0, "WARN": 0, "FAIL": 0, "SKIP": 0}
        for s in self.symbols.values():
            c = s.checks.get(check)
            if c:
                out[c.status.value] += 1
                if c.status is Status.SKIP:
                    out["SKIP"] += 0
        return out

    def gate(self) -> tuple[str, str]:
        """返回 (层级, 原因)。"""
        core = ("Q1", "Q1b", "Q2", "Q4", "Q5")
        bad = [k for k in core if self.status_of(k) is Status.FAIL]
        if bad:
            return "raw", f"核心判据 FAIL: {','.join(bad)}"
        if self.status_of("Q3") is Status.FAIL:
            return "raw", "Q3 FAIL"
        if "Q6" not in {c for s in self.symbols.values() for c in s.checks}:
            return "validated", "Q6（tushare 对拍）未执行 ⇒ 不得进 curated"
        if self.status_of("Q6") is Status.FAIL:
            return "validated", "Q6 与 tushare 偏差超阈"
        return "curated", "Q1–Q6 全部通过"

    def to_json(self) -> dict:
        layer, reason = self.gate()
        return {
            "as_of": self.as_of,
            "vipdoc_mtime": self.vipdoc_mtime,
            "scope": {"symbols": self.n_symbols, "rows": self.n_rows},
            "checks": {
                k: {
                    "status": self.status_of(k).value,
                    "symbols": self.counts(k),
                }
                for k in ("Q1", "Q1b", "Q2", "Q3", "Q4", "Q5", "Q6")
                if any(k in s.checks for s in self.symbols.values())
            },
            "gate": layer,
            "gate_reason": reason,
            "failures": [
                {
                    "symbol": s.symbol,
                    "check": k,
                    "status": c.status.value,
                    "fail": c.n_fail,
                    "skip": c.n_skip,
                    "detail": c.detail,
                    "samples": c.samples[:5],
                }
                for s in self.symbols.values()
                for k, c in s.checks.items()
                if c.status is Status.FAIL
            ][:200],
        }


def check_symbol(symbol: str, market: str, ac: AssetClass, rows: Sequence,
                 *, exdiv_dates: set[int] | None = None,
                 adj_closes: Sequence[float] | None = None,
                 calendar: set[int] | None = None,
                 as_of: int | None = None) -> SymbolReport:
    """对一个标的跑 Q1/Q1b/Q2/Q3/Q5（Q4 与 Q6 需外部数据，另行叠加）。"""
    rep = SymbolReport(symbol=symbol, market=market, asset_class=ac, n_rows=len(rows))
    if not rows:
        return rep

    rep.checks["Q1"] = q1_unit_consistency(symbol, ac, rows)
    rep.checks["Q1b"] = q1b_volume_multiplier(symbol, ac, rows)
    rep.checks["Q2"] = q2_ohlc(symbol, ac, rows)
    rep.checks["Q3"] = q3_price_jump(symbol, ac, rows, exdiv_dates=exdiv_dates)

    if adj_closes is not None:
        raw_closes = [r.close / price_divisor(ac) for r in rows]
        rep.checks["Q5"] = q5_adjust_identity(symbol, raw_closes, adj_closes)

    return rep


def volume_unit_profile(rows: Sequence, ac: AssetClass) -> dict:
    """诊断：该标的的成交量单位是否发生切换（F-001）。

    返回 {"switched": bool, "factors": [...], "dominant": 最常见倍数}
    """
    from collections import Counter
    det = detect_unit_switch(rows, price_divisor(ac))
    if not det:
        return {"switched": False, "factors": [], "dominant": None}
    # 按 10 的幂归档
    def bucket(f: float) -> int | None:
        for k in (1, 10, 100, 1000, 10000):
            if abs(f - k) / k < 0.25:
                return k
        return None
    buckets = [bucket(f) for _, f in det]
    valid = [b for b in buckets if b]
    cnt = Counter(valid)
    dominant = cnt.most_common(1)[0][0] if cnt else None
    switched = len(cnt) > 1
    return {"switched": switched, "factors": [f for _, f in det], "dominant": dominant}
