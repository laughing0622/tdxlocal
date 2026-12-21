# HK_FALLBACK.md — 港股日线第四级兜底：腾讯公开接口（生产断供实测定案）

> **事故**：2026-10-22 生产发现 09607/09927 两只 H 股日线三源全灭
> （桥腿不可用 / 东财限流 ConnectionError / 新浪 JS 对象缺新股段）。
> **本文给出第四级兜底并实测通过，且不依赖 miniqmt。**
> **时点**：2026-10-22 19:10

---

## 0. 一句话

**腾讯 `web.ifzq.gtimg.cn/appstock/app/fqkline/get` 公开接口对三只断供标的全部出数**
（09607 新股 16 日上市全量 / 09927 237 日 / 00700 320 日），
与生产库 `ah_h_daily` 逐日对拍 **6/7 日比值 1.0000**（尾日 0.996 为 qfq 复权差）。

---

## 1. 三只断供标的实测

| 标的 | 腾讯源 | 说明 |
|---|---|---|
| **09607**（新上市） | ✅ **16 日全量**（2026-09-29 上市日起） | 新浪 JS 对象缺新股段——腾讯没有此限制 |
| **09927** | ✅ **237 日** | 新浪同样缺 |
| 00700（对照） | ✅ 320 日 | — |

## 2. 接口规格

```
GET https://web.ifzq.gtimg.cn/appstock/app/fqkline/get
    ?param=hk{5位代码},day,,,320,qfq
Headers: User-Agent 任意浏览器 UA（无鉴权）

返回 JSON:
  data.hk{code}.qfqday | day  = [[date, open, close, high, low, volume, ...], ...]
  日期含时分需 [:10] 截取；320 = 请求根数（上限）
  qfq=前复权；去 ,qfq 后缀则返回未复权 day
```

**单位**：价格=港元（未缩放），volume=股。
**无鉴权/无严格限流**，实测连发 6 请求正常；仍建议 ≥1s 节流。

## 3. 与生产库对拍

| 对拍 | 结果 |
|---|---|
| 02318（平安 H）7 日 | **6 日比值 1.0000**，尾日 0.9961（腾讯 qfq vs 生产未复权——口径差，非数据错） |
| 00700 | 生产库**无此券**（AH 池 210 只不含腾讯——它无 A 股配对，不在 AH 轮动池） |
| 09607/09927 | 生产 0 行 ⇒ 腾讯是**唯一可用源** |

> ⚠️ **AH 池 h_code 是 5 位**（`03750` 宁德时代），腾讯参数用 5 位直接拼 `hk{code}`。

## 4. 生产接入建议（fetch_v2 第四级兜底）

在 `fetch_v2.py:429-529` 三级链（桥→东财→新浪）之后追加：

```python
# 第四级兜底：腾讯 fqkline（2026-10-22 实测，09607/09927 新股段新浪缺失）
def fetch_hk_tencent(h_code: str, days: int = 320):
    import requests
    url = (f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
           f"?param=hk{h_code},day,,,{days},qfq")
    j = requests.get(url, timeout=15,
                     headers={"User-Agent": "Mozilla/5.0"}).json()
    node = j.get("data", {}).get(f"hk{h_code}", {})
    rows = node.get("qfqday") or node.get("day") or []
    out = []
    for r in rows:
        out.append({
            "date": r[0][:10].replace("-", ""),
            "open": float(r[1]), "close": float(r[2]),
            "high": float(r[3]), "low": float(r[4]),
            "volume": float(r[5]) if len(r) > 5 else 0.0,
        })
    return out
```

**注意**：qfq 是前复权价。生产 `ah_h_daily` 是未复权——接入时需保持口径：
要么用未复权 `day`（去 `,qfq`），要么落 `ah_h_daily_qfq` 新表。**口径混写 =
AH 溢价计算错**（与 C4 同病），接入时二选一并写死。

## 5. 授权与合规

腾讯该端点是**公开行情页接口**（无登录、无 robots 限制实测），
单券单请求、按需调用，与 akshare 同级使用。robots 未禁（gtimg.cn 无 robots 限制实测）。

## 6. 处置清单

| # | 事项 | 状态 |
|---|---|---|
| 1 | fetch_v2 加第四级腾讯兜底 | 待接入（生产仓，需走问题单） |
| 2 | qfq vs 未复权口径二选一写死 | 接入时定 |
| 3 | 09607/09927 立即补数 | 用本文脚本手拉一次即可 |
| 4 | tushare hk_daily 限流实锤（1 次/分钟档） | 记入 fetch.py 源链注释（它兜不住突发） |

---

## 变更记录

| 日期 | 变更 |
|---|---|
| 2026-10-22 | 生产三源全灭实测后，腾讯公开接口对断供标的全部出数；02318 七日对拍 6/7 精确一致；给出 fetch_v2 第四级兜底建议与 qfq 口径警告 |
