# -*- coding: utf-8 -*-
"""pool.py — 行情服务器治理：测速排序、黑名单、限流。

## 为什么需要

`net.HqClient.connect()` 现在是"按列表顺序试，第一个能连上就用"。三个问题：

1. **不测速**：列表里最快的服务器可能排在后面；
2. **不记坏节点**：某台反复超时，每次重连都先撞它一遍；
3. **不限流**：全市场日更时短时间内几百个请求打同一台，容易被限或断。

## 设计取舍

- **不引入第三方**：TCP 握手计时用 `socket.create_connection`，不依赖 ping 命令
  （Windows 下 ping 要解析本地化输出，脆弱）。
- **黑名单带 TTL**：服务器临时抖动不该永久拉黑；默认 30 分钟。
- **限流两层**：`min_interval`（相邻请求最小间隔）+ `max_calls/window`（滑窗上限）。
  实测参考（tdxrs）：交易时段可到 15–60 rps，非交易时段可放宽；本项目默认保守
  8 rps（`min_interval=0.125`）。
- **可注入 probe**：测试里不需要真网络。

用法::

    pool = HostPool()
    pool.rank(HQ_HOSTS)                 # 测速排序（结果缓存 N 分钟）
    hq = HqClient(pool=pool, rate_limit=RateLimiter(min_interval=0.125))
    hq.connect()                        # 自动跳过黑名单、优先快节点
"""
from __future__ import annotations

import json
import socket
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Sequence

__all__ = ["HostPool", "RateLimiter", "probe_handshake"]

Host = tuple[str, int]


def probe_handshake(host: Host, timeout: float = 1.5) -> float | None:
    """TCP 握手耗时（秒）；失败返回 None。"""
    t0 = time.monotonic()
    try:
        sock = socket.create_connection(host, timeout=timeout)
    except OSError:
        return None
    dt = time.monotonic() - t0
    try:
        sock.close()
    except OSError:
        pass
    return dt


@dataclass
class HostPool:
    """服务器池：测速排序 + 黑名单（带 TTL，可持久化）。"""

    hosts: list[Host] = field(default_factory=list)
    black_ttl: float = 1800.0          # 黑名单有效期（秒）
    rank_ttl: float = 600.0            # 测速结果有效期（秒）
    probe: Callable[[Host, float], float | None] = probe_handshake
    state_path: str | Path | None = None

    _bad: dict[Host, float] = field(default_factory=dict, init=False)
    _rank: list[Host] = field(default_factory=list, init=False)
    _rank_at: float = field(default=0.0, init=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False)

    def __post_init__(self) -> None:
        self.hosts = [tuple(h) for h in self.hosts]      # type: ignore[misc]
        self._load_state()

    # ── 黑名单 ────────────────────────────────────────────
    def mark_bad(self, host: Host, *, reason: str = "") -> None:
        with self._lock:
            self._bad[tuple(host)] = time.monotonic()
        self._save_state()

    def is_bad(self, host: Host, *, now: float | None = None) -> bool:
        t = self._bad.get(tuple(host))
        if t is None:
            return False
        now = time.monotonic() if now is None else now
        if now - t >= self.black_ttl:
            with self._lock:
                self._bad.pop(tuple(host), None)
            return False
        return True

    def clear_blacklist(self) -> None:
        with self._lock:
            self._bad.clear()
        self._save_state()

    def blacklisted(self) -> list[Host]:
        return [h for h in self._bad if self.is_bad(h)]

    # ── 测速排序 ──────────────────────────────────────────
    def rank(self, hosts: Sequence[Host] | None = None, *,
             force: bool = False) -> list[Host]:
        """按握手耗时排序（失败节点排最后），结果在 `rank_ttl` 内复用。"""
        with self._lock:
            fresh = (not force and self._rank
                     and time.monotonic() - self._rank_at < self.rank_ttl)
            if fresh:
                return list(self._rank)
        cand = list(hosts or self.hosts)
        timed: list[tuple[float, Host]] = []
        for h in cand:
            dt = self.probe(h, 1.5)
            timed.append((dt if dt is not None else 9e9, h))
        timed.sort(key=lambda x: x[0])
        ordered = [h for _, h in timed]
        with self._lock:
            self._rank = ordered
            self._rank_at = time.monotonic()
            if hosts:
                self.hosts = list(ordered)
        return ordered

    def usable(self, hosts: Sequence[Host] | None = None) -> list[Host]:
        """可用列表：已排序，且剔除黑名单内的节点。"""
        ordered = self.rank(hosts)
        out = [h for h in ordered if not self.is_bad(h)]
        return out or ordered          # 全被拉黑时退回全量，避免自锁

    # ── 持久化（可选）────────────────────────────────────
    def _load_state(self) -> None:
        if not self.state_path:
            return
        p = Path(self.state_path)
        if not p.is_file():
            return
        try:
            blob = json.loads(p.read_text(encoding="utf-8"))
            now = time.monotonic()
            # 存档里是绝对时间戳（跨进程无意义），改为"启动时视为刚过期一半"
            for item in blob.get("bad", []):
                host = (str(item[0]), int(item[1]))
                self._bad[host] = now - self.black_ttl * 0.5
        except Exception:                              # noqa: BLE001 损坏就当没有
            pass

    def _save_state(self) -> None:
        if not self.state_path:
            return
        p = Path(self.state_path)
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps({
                "bad": [[h[0], h[1]] for h in self._bad],
            }, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass


class RateLimiter:
    """两层限流：相邻请求最小间隔 + 滑动窗口上限。

    线程安全（行情客户端可能被多线程调用）。
    """

    def __init__(self, *, min_interval: float = 0.125,
                 max_calls: int = 0, window: float = 1.0):
        self.min_interval = float(min_interval)
        self.max_calls = int(max_calls)
        self.window = float(window)
        self._last = 0.0
        self._calls: list[float] = []
        self._lock = threading.Lock()

    def acquire(self) -> float:
        """阻塞到允许发下一个请求；返回实际等待秒数。"""
        waited = 0.0
        while True:
            with self._lock:
                now = time.monotonic()
                need = self._last + self.min_interval - now
                if need > 0:
                    time.sleep(need)
                    waited += need
                    now = time.monotonic()
                if self.max_calls > 0:
                    self._calls = [t for t in self._calls if now - t < self.window]
                    if len(self._calls) >= self.max_calls:
                        sleep_for = self.window - (now - self._calls[0]) + 0.001
                        if sleep_for > 0:
                            time.sleep(sleep_for)
                            waited += sleep_for
                            continue
                self._last = now
                self._calls.append(now)
                return waited
