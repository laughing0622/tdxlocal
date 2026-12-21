"""quality.py — 数据质量判据 Q1/Q1b–Q6（本项目的命门）。

规格正文 = docs/DATA_QUALITY.md。本模块只实现判据，不负责 IO。

设计原则（每条都必须能抓到「故意注入的错误」）：
  - 每个 check 返回 CheckResult，status ∈ {PASS, WARN, FAIL, SKIP}
  - SKIP 独立计数：SKIP 率过高本身即 FAIL（防「全跳过当通过」）
  - 检查必须带 scope（覆盖多少标的/行），防「只跑一只就报绿」
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable, Sequence

from .units import AssetClass, convert_day, price_divisor


class Status(str, Enum):
    PASS = "PASS"
    WARN = "WARN"
    FAIL = "FAIL"
    SKIP = "SKIP"


@dataclass
class CheckResult:
    name: str
    status: Status
    detail: str = ""
    n_pass: int = 0
    n_fail: int = 0
    n_skip: int = 0
    n_exempt: int = 0      # 按设计规则豁免（如除权日），不计入 SKIP 率
    samples: list[str] = field(default_factory=list)   # 失败样本，最多留 20 条

    def add_fail(self, msg: str) -> None:
        self.n_fail += 1
        if len(self.samples) < 20:
            self.samples.append(msg)

    def finalize(self, *, fail_on_any: bool = True, skip_ratio_limit: float = 0.05,
                 check_skip_ratio: bool = True) -> CheckResult:
        """结案判定。

        skip_ratio_limit 用于防「全跳过当通过」的假绿，但它只对**批量扫描**有意义：
        单标的、样本极少时（如 1 行被除权豁免），跳过率天然是 100%，若也判 FAIL
        就会把「正确的豁免」变成「失败」——这是假阳性，会逼人不看告警。

        故：`check_skip_ratio=False` 供「本来就按规则豁免」的检查（Q3 除权豁免）使用；
        批量聚合方（报告层）再对总 SKIP 率做一次统一判定。
        """
        total = self.n_pass + self.n_fail + self.n_skip
        if check_skip_ratio and total and self.n_skip / total > skip_ratio_limit:
            self.status = Status.FAIL
            self.detail = (self.detail + f" | SKIP 率 {self.n_skip}/{total} 超限 "
                           f"{skip_ratio_limit:.0%}（防「全跳过当通过」）").strip(" |")
            return self
        if self.n_fail == 0:
            # 全豁免（按规则本该跳过，如除权日）⇒ PASS；
            # 无豁免且无通过项 ⇒ 明确标 SKIP，不得伪装成 PASS。
            self.status = Status.SKIP if (self.n_pass == 0 and self.n_exempt == 0) else Status.PASS
        elif fail_on_any:
            self.status = Status.FAIL
        else:
            self.status = Status.WARN
        return self


# ── Q1/Q1b 单位自洽（隐含倍数合法集）─────────────────────────────
# 隐含倍数 m = amount / (close × raw_vol)：
#   ≈1   = 原始 volume 就是「股/份/张」
#   ≈10  = 转债口径（amount 元×10，见 FINDINGS F-005）
#   ≈100 = 原始 volume 是「手」（F-001：单位可逐日切换，属合法）
# 锚窗容差 ±45%：全市场抽样 94.3 万行的锚内最大实测漂移 39.55%
# （转债 125887 20110816）；锚窗 [a/(1+tol), a×(1+tol)] 互不重叠。
# 标定脚本：scripts/calibrate_multiplier.py（seed=20261021，可复现）。
_ANCHOR_TOL = 0.45

#: 类别无关的物理合法集（Q1b）：任何说得通的 volume 记录单位
_MULTIPLIER_ANCHORS_GLOBAL: tuple[float, ...] = (1.0, 10.0, 100.0)

#: 按类别的口径契约（Q1，比 Q1b 更严）。抽样证据（200 文件/类 × 全史）：
#:   stock 658,687 行：99.998% ≈1（B股 900938/900953 全史 ≈0.1 属异口径，如实 FAIL）
#:   etf   176,344 行：99.75% ≈1 + 0.25% ≈100（F-001 的「手」单位切换行）
#:   cb    138,134 行：100% ≈10
_MULTIPLIER_ANCHORS_BY_CLASS: dict[AssetClass, tuple[float, ...]] = {
    AssetClass.STOCK: (1.0, 100.0),
    AssetClass.ETF: (1.0, 100.0),
    AssetClass.CB: (10.0,),
}


def _nearest_anchor_drift(m: float, anchors: Sequence[float]) -> tuple[float, float]:
    """返回 (最近锚点, 相对漂移 |m/锚点 − 1|)。"""
    best_a, best_d = 0.0, float("inf")
    for a in anchors:
        d = abs(m / a - 1.0)
        if d < best_d:
            best_a, best_d = a, d
    return best_a, best_d


def _multiplier_check(name: str, symbol: str, ac: AssetClass, rows: Sequence,
                      anchors: Sequence[float], tol: float) -> CheckResult:
    """Q1/Q1b 共同内核：逐行验证 m 落在锚点集 ±tol 窗内。"""
    r = CheckResult(name, Status.SKIP)
    if ac in (AssetClass.INDEX, AssetClass.UNKNOWN):
        for _ in rows:
            r.n_skip += 1          # 指数 amount 不可信（F-003）；未知类无倍率可谈
        return r.finalize()
    div = price_divisor(ac)
    for raw in rows:
        if raw.volume <= 0:
            r.n_skip += 1          # 停牌/零成交，无法算倍数
            continue
        price = raw.close / div
        if price <= 0:
            r.add_fail(f"{symbol} {raw.date}: close={raw.close} <= 0")
            continue
        if raw.amount <= 0:
            r.add_fail(f"{symbol} {raw.date}: 有量无额 vol={raw.volume}")
            continue
        m = raw.amount / (price * raw.volume)
        a, drift = _nearest_anchor_drift(m, anchors)
        if drift <= tol:
            r.n_pass += 1
        else:
            r.add_fail(f"{symbol} {raw.date}: 隐含倍数 m={m:.4f} 距最近锚点 {a:g} "
                       f"漂移 {drift:.1%} > {tol:.0%}（不属任何已知记录单位）")
    return r.finalize()


def q1_unit_consistency(symbol: str, ac: AssetClass, rows: Sequence, *,
                        tol: float = _ANCHOR_TOL) -> CheckResult:
    """Q1 单位自洽 —— 隐含倍数必须落在**该类别**的合法口径集内。

    旧实现（固定 scale + |amount/vol − close| < 1%）已被真实数据证伪（F-008）：
      1. amount/vol 是当日均价（VWAP）不是 close，1% 容差把正常日内漂移判错
         （600000 参考股 5/60 行 FAIL，偏差仅 1.17–1.63%）；
      2. 固定 scale 假设 volume 单位恒定，把 F-001 的「手」单位行判成 ~10000% 偏差
         （588000 34/60 行 FAIL）。
    现按 docs/DATA_QUALITY.md §1 的规格实现：校验原始 volume 的隐含倍数。
    单位切换（≈1 ↔ ≈100）是**合法**的（F-001），本判据不得报错。

    比 Q1b 更严：股票/ETF 出现 m≈10、转债出现 m≈1 都是口径异常。
    ⚠️ 行级证据无法区分「amount×100 损坏」与「vol 按手记录」（数学同构），
       那类错误由 Q6 跨源对拍负责；转换器/消费端错误同样归 Q6（见 F-008）。
    """
    anchors = _MULTIPLIER_ANCHORS_BY_CLASS.get(ac, _MULTIPLIER_ANCHORS_GLOBAL)
    return _multiplier_check("Q1", symbol, ac, rows, anchors, tol)


def q1b_volume_multiplier(symbol: str, ac: AssetClass, rows: Sequence, *,
                          anchors: Sequence[float] = _MULTIPLIER_ANCHORS_GLOBAL,
                          tol: float = _ANCHOR_TOL) -> CheckResult:
    """Q1b 成交量隐含倍数合法性（类别无关的物理层）。

    m = amount / (close × raw_vol) 必须落在 {≈1, ≈10, ≈100} 某个锚点的
    [a/(1+tol), a×(1+tol)] 窗内。能抓**单位切换之外**的异常：
    m≈1000（字段损坏/口径灾难）、m≈0.1（B股异口径）、m≈50（不属任何单位）。
    """
    return _multiplier_check("Q1b", symbol, ac, rows, tuple(anchors), tol)


# ── Q2 OHLC 合法性 ────────────────────────────────────────────────
def q2_ohlc(symbol: str, ac: AssetClass, rows: Sequence) -> CheckResult:
    r = CheckResult("Q2", Status.SKIP)
    for raw in rows:
        conv = convert_day(raw, ac)
        o, h, l, c = conv.open, conv.high, conv.low, conv.close
        bad = []
        if not (l <= min(o, c) <= max(o, c) <= h):
            bad.append(f"OHLC 越界 O={o} H={h} L={l} C={c}")
        if h < l:
            bad.append(f"high<low H={h} L={l}")
        if min(o, h, l, c) <= 0:
            bad.append(f"非正价格 O={o} H={h} L={l} C={c}")
        if bad:
            r.add_fail(f"{symbol} {raw.date}: " + "; ".join(bad))
        else:
            r.n_pass += 1
    return r.finalize()


# ── Q3 涨跌幅越界 ─────────────────────────────────────────────────
# 各类别单日涨跌幅报警上限（含容差）
_CHG_LIMIT = {
    AssetClass.STOCK: 0.11,      # 主板 ±10%，双创 ±20% 走宽阈值见下
    AssetClass.ETF: 0.11,
    AssetClass.CB: 0.50,
    AssetClass.INDEX: 0.15,
}


def _chg_limit_for(symbol: str, ac: AssetClass) -> float:
    if ac is AssetClass.STOCK and symbol[:3] in ("688", "689", "300", "301"):
        return 0.21              # 科创板/创业板 ±20%
    return _CHG_LIMIT[ac]


def q3_price_jump(symbol: str, ac: AssetClass, rows: Sequence, *,
                  exdiv_dates: set[int] | None = None) -> CheckResult:
    """相邻交易日涨跌幅越界告警。

    ⚠️ 必须先排除除权日（exdiv_dates），否则分红季会刷出海量假阳性，
       最终导致告警疲劳（见 docs/DATA_QUALITY.md §3）。
    """
    ex = exdiv_dates or set()
    r = CheckResult("Q3", Status.SKIP)
    limit = _chg_limit_for(symbol, ac)
    prev_close = None
    for raw in rows:
        conv = convert_day(raw, ac)
        c = conv.close
        if prev_close is not None and prev_close > 0:
            if raw.date in ex:
                # 除权日豁免：计入 n_exempt，既不算 PASS 也不算 SKIP
                r.n_exempt += 1
                r.n_skip += 1
            else:
                chg = abs(c / prev_close - 1.0)
                if chg > limit:
                    r.add_fail(f"{symbol} {raw.date}: 涨跌幅 {chg:.2%} > 阈值 {limit:.0%} "
                               f"(prev={prev_close} now={c})")
                else:
                    r.n_pass += 1
        prev_close = c
    # 越界多为行情异常（非数据错）⇒ WARN 而非 FAIL；
    # 除权豁免是设计行为，不参与 SKIP 率判定。
    return r.finalize(fail_on_any=False, check_skip_ratio=False)


# ── Q4 缺失与断档 ─────────────────────────────────────────────────
def build_trading_calendar(all_last_dates: Iterable[int]) -> set[int]:
    """用「当日有交易记录的标的数量」构造交易日历（不依赖外部源）。

    简化版：取某日出现的标的数 >= 当年最大值的 50% 视为交易日。
    生产版应改为「全市场当日成交量 > 0 的标的数」统计。
    """
    from collections import Counter
    cnt = Counter(all_last_dates)
    if not cnt:
        return set()
    peak = max(cnt.values())
    return {d for d, n in cnt.items() if n >= peak * 0.5}


def q4_missing(symbol: str, dates: Sequence[int], calendar: set[int], *,
               first_date: int | None = None, last_date: int | None = None,
               as_of: int | None = None,
               long_suspend_days: int = 20,
               active_threshold_days: int = 30) -> CheckResult:
    """比对交易日历，统计缺失。

    退市/长期停牌是正确的"末日停在过去"，不是数据缺失 —— 必须先判活性。
    """
    r = CheckResult("Q4", Status.SKIP)
    if not dates:
        r.n_skip += 1
        return r.finalize()

    f = first_date if first_date is not None else min(dates)
    l = last_date if last_date is not None else max(dates)

    # 活性判定：末日距今过久 ⇒ 视为非活跃（退市/长停），不参与缺失 FAIL
    if as_of is not None:
        gap = _days_between(l, as_of)
        if gap is not None and gap > active_threshold_days:
            r.n_skip += 1
            r.detail = f"非活跃（末日 {l} 距 as_of {gap} 天 > {active_threshold_days}）"
            r.status = Status.SKIP          # 明确标 SKIP，不得伪装 PASS
            return r

    have = set(dates)
    window = sorted(d for d in calendar if f <= d <= l)
    missing = [d for d in window if d not in have]

    # 连续缺失分段
    segs: list[tuple[int, int]] = []
    if missing:
        start = prev = missing[0]
        for d in missing[1:]:
            if _next_index(calendar, prev) == d:
                prev = d
            else:
                segs.append((start, prev))
                start = prev = d
        segs.append((start, prev))

    long_segs = [(a, b) for a, b in segs if _count_in(calendar, a, b) > long_suspend_days]
    if missing:
        r.n_pass += len(window) - len(missing)
        r.add_fail(f"{symbol}: 缺 {len(missing)} 日，最长连续段 "
                   f"{max((_count_in(calendar, a, b) for a, b in segs), default=0)} 日")
        if long_segs:
            r.detail = f"长期停牌段 {len(long_segs)} 个"
    else:
        r.n_pass += len(window) or 1
    return r.finalize(fail_on_any=True)


# ── Q5 复权恒等式 ─────────────────────────────────────────────────
def q5_adjust_identity(symbol: str, raw_closes: Sequence[float],
                       adj_closes: Sequence[float], *,
                       dates: Sequence[int] | None = None,
                       exdiv_dates: set[int] | None = None,
                       tol: float = 0.02) -> CheckResult:
    """复权不该创造也不可能消灭一天内的涨跌幅（只抹平除权跳空）。

    V1: |adj 涨跌幅| <= |raw 涨跌幅| + tol

    ⚠️ **必须排除除权日**（`exdiv_dates`）。理由（2026-10-21 实测）：
       除权日恰好是复权**要改变**波动的那一天（原始 -23% → 复权 +0.3%）。
       若不排除，Q5 会在每次分红送转时报越界 —— 那是设计行为，不是错误。
       实测：600000/000001 各有 1~2 处越界，全部落在除权日；排除后归零。

    ⚠️ **必须排除长期停牌复牌日**。实测 600519 于 20060525 出现 56.69% 的「日涨跌」，
       实际是与前一条记录相隔 **30 天**（停牌复牌），不是除权，也不是数据错。
       若提供 `dates`，则相邻日间隔 > `max_gap_days` 的对自动跳过。
    """
    r = CheckResult("Q5", Status.SKIP)
    ex = exdiv_dates or set()
    n = min(len(raw_closes), len(adj_closes))
    for i in range(1, n):
        rp, rc = raw_closes[i - 1], raw_closes[i]
        ap, ac = adj_closes[i - 1], adj_closes[i]
        if min(rp, rc, ap, ac) <= 0:
            r.n_skip += 1
            continue
        # 排除除权日（复权本就要改这里）
        if dates is not None and len(dates) > i and dates[i] in ex:
            r.n_exempt += 1
            continue
        # 排除长间隔（停牌复牌不是「一天内」的涨跌）
        if dates is not None and len(dates) > i:
            gap = _days_between(dates[i - 1], dates[i])
            if gap is not None and gap > 10:
                r.n_exempt += 1
                continue
        raw_chg = abs(rc / rp - 1.0)
        adj_chg = abs(ac / ap - 1.0)
        if adj_chg > raw_chg + tol:
            r.add_fail(f"{symbol} idx={i}: 复权涨跌幅 {adj_chg:.4f} > 原始 {raw_chg:.4f} + {tol}")
        else:
            r.n_pass += 1
    return r.finalize(check_skip_ratio=False)


# ── 工具 ──────────────────────────────────────────────────────────
def _days_between(yyyymmdd_a: int, yyyymmdd_b: int) -> int | None:
    import datetime as _dt
    try:
        a = _dt.date(yyyymmdd_a // 10000, yyyymmdd_a // 100 % 100, yyyymmdd_a % 100)
        b = _dt.date(yyyymmdd_b // 10000, yyyymmdd_b // 100 % 100, yyyymmdd_b % 100)
    except ValueError:
        return None
    return (b - a).days


def _next_index(cal: set[int], d: int) -> int | None:
    later = [x for x in cal if x > d]
    return min(later) if later else None


def _count_in(cal: set[int], a: int, b: int) -> int:
    return sum(1 for x in cal if a <= x <= b)

def q7_xdxr_crosscheck(rows, events, *, jump_tol: float = 0.11,
                       date_key: str = "date",
                       close_key: str = "close") -> dict:
    """Q7 除权日交叉验证：**价格跳空** vs **gbbq 事件**。

    思路（tdx2db 的 `preclose` 隐式检测法）：真实除权日必然出现价格跳空
    （幅度超过涨跌停即不可能是正常交易）。于是：

    - `suspected_but_no_event`：跳空很大却没有 gbbq 事件 ⇒ **事件漏了**
      （或该日有别的公司行为，如停复牌/缩股）；
    - `event_but_no_jump`：有事件却几乎没跳空 ⇒ **事件可能有误**
      （或该事件是份额折算这类不影响价格的方向）；
    - 两者都为 0 才说明"价格与事件表自洽"。

    返回 ``{suspected_but_no_event: [...], event_but_no_jump: [...],
    checked_days: n, jump_tol: tol}``。
    """
    def _get(r, key, fallback_idx):
        if isinstance(r, dict):
            return r.get(key)
        return getattr(r, key, None) if hasattr(r, key) else r[fallback_idx]

    closes: list[tuple[int, float]] = []
    for r in rows:
        d = _get(r, date_key, 0)
        c = _get(r, close_key, 4)
        if d is None or c is None:
            continue
        closes.append((int(d), float(c)))
    closes.sort()

    ev_dates = set()
    for e in events:
        d = e.get("date") if isinstance(e, dict) else getattr(e, "date", None)
        if d is not None:
            ev_dates.add(int(d))

    suspected, unused = [], []
    for i in range(1, len(closes)):
        d0, c0 = closes[i - 1]
        d1, c1 = closes[i]
        if not c0:
            continue
        jump = abs(c1 / c0 - 1.0)
        big = jump > jump_tol
        has_ev = d1 in ev_dates
        if big and not has_ev:
            suspected.append({"date": d1, "jump": round(jump, 4)})
        elif has_ev and not big:
            unused.append({"date": d1, "jump": round(jump, 4)})

    for d in sorted(ev_dates):
        if not any(d == c[0] for c in closes):
            unused.append({"date": d, "jump": None, "reason": "该事件日不在行情里"})

    return {
        "suspected_but_no_event": suspected,
        "event_but_no_jump": unused,
        "checked_days": len(closes),
        "jump_tol": jump_tol,
    }

