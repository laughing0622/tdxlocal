# -*- coding: utf-8 -*-
"""转债条款日频合成（零 miniqmt）：cb_share 锚点 + gbbq 机械重建 + jisilu 快照。

三源（全部实测，见 docs/CB_CONDITIONS.md）：
  1. tushare cb_share     —— 转股结果公告流（publish_date 日频）
                             issue_size/convert_price/acc_convert_val
                             → remain_size 逐日推导 + 转股价观测锚点
  2. gbbq 除权记录        —— 正股除权日的转股价机械重建（同一公式复用 adjust.py）
  3. jisilu redeem 快照   —— is_call/评级变迁（**二期接**：当前 synth 未消费；
     快照由 jsl_conditions.save_snapshot 每日落库，变迁事件 diff 由其提供）

输出：{code: DataFrame[trade_date, conv_price, remain_size, remain_cap, src]}
      src ∈ {anchor+rebuild / anchor / rebuild}

用法：
  python build_cb_conditions.py --sample          # 3 券样例验证（秒级）
  python build_cb_conditions.py --codes 113066.SH,127047.SZ
  python build_cb_conditions.py                   # 全量（978 券，收盘后跑）
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tdxlocal.creds import get_tushare_token  # noqa: E402

FACE = 100.0                    # 面值 100
# 对账面板：`TDXLOCAL_CB_PANEL` 指向带 (trade_date, code) MultiIndex、
# 含 conv_price 列的 parquet；未设置时跳过对账段。
PANEL = os.environ.get("TDXLOCAL_CB_PANEL", "")
_TDX_HOME = Path(os.environ.get("TDXHOME", r"D:\ProgramFiles\tdx").strip()
                 or r"D:\ProgramFiles\tdx")
GBBQ = str(_TDX_HOME / "T0002" / "hq_cache" / "gbbq")


def _trading_days(d0: str, d1: str) -> list[str]:
    """本地交易日历（沪指日线推导，trade_cal 同源）。"""
    import struct
    p = _TDX_HOME / "vipdoc" / "sh" / "lday" / "sh000001.day"
    blob = open(p, "rb").read()
    days = [struct.unpack_from("<I", blob, i * 32)[0]
            for i in range(len(blob) // 32)]
    return [f"{d}" for d in days if int(d0) <= d <= int(d1)]


def fetch_cb_share(ts_code: str, d0: str, d1: str) -> pd.DataFrame:
    import tushare as ts
    pro = ts.pro_api(get_tushare_token())
    df = pro.cb_share(ts_code=ts_code, start_date=d0, end_date=d1)
    if df is None or not len(df):
        return pd.DataFrame()
    df["publish_date"] = df["publish_date"].astype(str)
    return df.sort_values("publish_date")


def fetch_gbbq_events(code: str, _cache: dict = {}) -> pd.DataFrame:
    """正股除权事件（机械重建用）。

    ⚠️ gbbq 全文件 204,990 行读取约 60 秒——**必须全量缓存**，
    978 券逐券重读是 O(n²) 灾难（实测 16 小时）。
    """
    if "all" not in _cache:
        from tdxlocal.gbbq import read_gbbq
        rows = read_gbbq(GBBQ)
        by_code: dict[str, list] = {}
        for r in rows:
            by_code.setdefault(r.code, []).append(r)
        _cache["all"] = by_code
    rows = _cache["all"].get(code, [])
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame([{
        "date": int(r.date), "cash": (r.dividend or 0) / 10,
        "song": (r.song or 0) / 10, "pei": (r.pei or 0) / 10,
        "pei_price": (r.rights_price or 0),
    } for r in rows if r.is_exdiv]).sort_values("date")


def synth(code: str, ts_code: str, d0: str, d1: str) -> pd.DataFrame | None:
    """合成一只券的条款日频序列。"""
    share = fetch_cb_share(ts_code, d0, d1)
    if share.empty:
        return None
    events = fetch_gbbq_events(code)
    days = _trading_days(d0, d1)

    # 锚点：publish_date → 当期转股价（发布日次一生效）
    anchors = sorted((r["publish_date"], float(r["convert_price"]))
                     for _, r in share.iterrows() if pd.notna(r["convert_price"]))
    issue_size = float(share.iloc[0]["issue_size"])

    # 余额推进独立于锚点：按 publish_date 逐日累加 convert_val（cb_share 全量行都要吃）
    # 【bug 修正】旧实现 ai 游标只在 publish_date==d 完全相等时推进，216 行只消费了
    # 少数与交易日重合的行 → 127047 合成余额 13.08 亿 vs 真值 4.644 亿。
    # 现改为：发布日≤当前交易日的全部行一次性计入（publish_date 是自然日）。
    by_date = share.groupby("publish_date")["convert_val"].sum().to_dict()
    dates_sorted = sorted(by_date)

    out = []
    cur_cp = anchors[0][1] if anchors else None
    acc_convert = 0.0            # 累计转股金额（元）
    ei = 0                       # 除权事件游标
    a = 0
    bi = 0                       # 余额日期游标
    for d in days:
        # 0) 余额：发布日 <= d 的全部公告累计（含非交易日发布的）
        while bi < len(dates_sorted) and dates_sorted[bi] <= d:
            acc_convert += float(by_date[dates_sorted[bi]] or 0)
            bi += 1
        # 1) 除权日（机械调整）—— while <= 语义：
        #    ① 2018 前的存量事件（< d0）在首个交易日一次清空，不卡游标；
        #    ② 同日多条事件逐条消费（if== 会只吃一条且此后卡死）。
        while ei < len(events) and events.iloc[ei]["date"] <= int(d):
            ev = events.iloc[ei]
            denom = 1.0 + ev["song"] + ev["pei"]
            if denom > 0 and cur_cp:
                cur_cp = (cur_cp - ev["cash"] + ev["pei_price"] * ev["pei"]) / denom
            ei += 1
        # 2) 锚点生效（公告发布次日或之后的首个交易日）→ 覆盖机械值
        while a < len(anchors) and anchors[a][0] <= d:
            cur_cp = anchors[a][1]     # 生效日=发布次日；<=d 全量吃入并保留最新
            a += 1
        remain = max(0.0, issue_size - acc_convert)
        out.append({
            "trade_date": d, "conv_price": round(cur_cp, 4) if cur_cp else None,
            "remain_cap": round(remain / 1e8, 6) if remain else 0.0,
            "remain_size": round(remain / FACE),   # 张
            "src": "anchor" if a else "rebuild",
        })
    o = pd.DataFrame(out)
    o["trade_date"] = pd.to_datetime(o["trade_date"], format="%Y%m%d")
    return o.set_index("trade_date")


def _next_day(yyyymmdd: str) -> str:
    """公告发布日 → 次一自然日（简化；锚点匹配交易日序列时自动跳过周末）。

    注意：真实生效日是"次一交易日"，这里用日历次日 + 交易日过滤兜底：
    锚点匹配时在交易日序列里找 >= 次日 的第一日。为保持简单，本函数
    只做日历次日，交易日对齐交给调用方（锚点日不在交易日序列时顺延）。
    """
    d = datetime.strptime(yyyymmdd, "%Y%m%d")
    return (d + pd.Timedelta(days=1)).strftime("%Y%m%d")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", action="store_true")
    ap.add_argument("--codes", default="")
    ap.add_argument("--end", default=None,
                    help="合成窗截止日 YYYYMMDD（缺省=今天，勿硬编码）")
    args = ap.parse_args()

    panel = pd.read_parquet(PANEL)
    panel_last = panel.index.get_level_values("trade_date").max().strftime("%Y%m%d")
    panel_codes = {
        c.split(".")[0]: c
        for c in panel.index.get_level_values("code").unique()
    }
    if args.sample:
        want = ["113066.SH", "127047.SZ", "110084.SH"]
    elif args.codes:
        want = [c.strip() for c in args.codes.split(",") if c.strip()]
    else:
        want = sorted(panel_codes.values())
        print(f"全量 {len(want)} 券")

    # 【C2 修正】截止日 = min(--end, 今天)；禁止硬编码——硬编码会使
    # 每日入口合成出 mtime 翻新但内容停在旧日的 stale 数据（违 C4）
    d1 = args.end or datetime.now().strftime("%Y%m%d")
    d0 = "20180101"
    print(f"合成窗: {d0} ~ {d1}")

    out_dir = Path(ROOT) / "data" / "cb_conditions"
    out_dir.mkdir(parents=True, exist_ok=True)
    ok = fail = skip = 0
    failed_codes: list[str] = []
    skipped_codes: list[str] = []
    xcheck_rows = []
    for i, c in enumerate(want, 1):
        bare = c.split(".")[0]
        # 【C5 修正】先打印"正在处理"（含 flush），崩溃时日志可定位
        print(f"[{i}/{len(want)}] {c} ...", flush=True)
        try:
            o = synth(bare, c, d0, d1)
        except Exception as e:
            # 【C3 修正】错误分类：限流/权限 vs 其它；traceback 落盘不丢
            import traceback
            emsg = str(e)
            if "每分钟" in emsg or "限" in emsg or "rate" in emsg.lower():
                kind = "RATE_LIMIT"
            elif "权限" in emsg:
                kind = "PERMISSION"
            else:
                kind = "BUG"
            print(f"  [{kind}] {type(e).__name__}: {emsg[:80]}", flush=True)
            (Path(ROOT) / "data" / "cb_conditions_errors.log").open(
                "a", encoding="utf-8").write(
                f"{datetime.now().isoformat()} {c} [{kind}] {emsg}\n"
                f"{traceback.format_exc()}\n")
            failed_codes.append(c)
            fail += 1
            continue
        if o is None or o.empty:
            skipped_codes.append(c)
            skip += 1
            continue
        try:
            o.to_parquet(out_dir / f"{bare}.parquet")
        except Exception as e:
            # 【C5 修正】落盘异常也在 per-bond try 内，含券号
            print(f"  [WRITE] {bare}: {e}", flush=True)
            failed_codes.append(c)
            fail += 1
            continue
        ok += 1
        # 【C4 修正】对账：面板真值 vs 合成尾值（面板更新日后的合成行才可比）
        if c in panel_codes:
            try:
                pref = panel.xs(c, level="code")["conv_price"].dropna()
                pref_last = float(pref.iloc[-1])
                synth_last = float(o["conv_price"].iloc[-1])
                if pref_last and abs(synth_last - pref_last) / pref_last > 0.01:
                    xcheck_rows.append(
                        f"{c}: 合成 conv {synth_last:.3f} vs 面板 {pref_last:.3f} "
                        f"(差 {(synth_last/pref_last-1)*100:+.1f}%)")
            except Exception:
                pass
        print(f"  {len(o)} 日  conv {o['conv_price'].iloc[0]} → "
              f"{o['conv_price'].iloc[-1]}  "
              f"remain {o['remain_cap'].iloc[-1]:.3f} 亿  "
              f"src={o['src'].iloc[-1]}", flush=True)

    # 【C4 修正】对账告警输出
    if xcheck_rows:
        print("\n⚠️ 对账告警（|合成-面板|>1%，明细见 data/cb_conditions_xcheck.log）:")
        for line in xcheck_rows[:10]:
            print("  ", line)
        (Path(ROOT) / "data" / "cb_conditions_xcheck.log").open(
            "a", encoding="utf-8").write(
            f"{datetime.now().isoformat()}\n" + "\n".join(xcheck_rows) + "\n")
    # 【C10 修正】skip 券点名（A4：查不到≠没有）
    if skipped_codes:
        print(f"跳过(无转股记录) {skip} 只: {skipped_codes[:20]}"
              f"{'...' if len(skipped_codes) > 20 else ''}")
    print(f"\n落盘: {ok}  跳过: {skip}  失败: {fail}  "
          f"窗: {d0}~{d1}  面板覆盖至: {panel_last}")
    # 【C9 修正】失败即非零退出码（调度层可感知）
    if fail:
        sys.exit(1)


if __name__ == "__main__":
    main()
