# -*- coding: utf-8 -*-
"""test_volume_decode.py — 停牌标的的成交量解码守卫。

回归用例来源（2026-10-28 实测）：110076 停牌后 4 根 5 分钟线，
线上返回的 vol/amount 字段是 0，但 `decode_volume` 解出
`5.877471754111438e-41`（≈ 2**-127 的尾数残渣）。

原算法在 ivol=0 时 logpoint=0，四个尾数分量全乘 0，
只有 xmm6 = 2**-127 这一项没被清零 → 返回非零垃圾值。
违反项目「不产生静默错值」原则，必须锁死。
"""
from __future__ import annotations

import pytest

from tdxlocal_core.wire import decode_volume

RESIDUE = 5.877471754111438e-41        # 修复前的实际观测值


def test_zero_decodes_to_exact_zero():
    """ivol=0（停牌）必须返回精确 0.0，不能是浮点残渣。"""
    assert decode_volume(0) == 0.0
    assert decode_volume(0) != RESIDUE


def test_no_residue_for_zero_padded_fields():
    """任何 0 输入都不得产生 <= 1e-30 的非零残渣。"""
    for ivol in (0, 0x00000000):
        v = decode_volume(ivol)
        assert v == 0.0, f"ivol={ivol:#x} 解出残渣 {v!r}"


def test_real_volumes_unchanged():
    """修复只动 ivol==0 这一个输入，其它位模式必须原样返回。

    注意：极小的非零 ivol（如 0x1）同样解出 ~5.87e-39，这不是残渣而是
    算法在该位模式下的真实输出 —— 因此修法只能卡 `ivol == 0`，
    **不能**用「小于某个阈值就归零」的守卫（会误杀 0x30000000 → 4.66e-10
    这类真实量级）。
    """
    assert decode_volume(1) == pytest.approx(5.87747245476067e-39)
    assert decode_volume(0x30000000) == pytest.approx(4.656612873077393e-10)
    assert decode_volume(0x40000000) == pytest.approx(2.0)
    assert decode_volume(0x45800000) == pytest.approx(4096.0)


def test_zero_is_the_only_special_case():
    """不可用统一阈值守卫：0x30000000 的真实输出已低于 1e-9。"""
    assert decode_volume(0x30000000) < 1e-9      # 真实值就低于阈值
    assert decode_volume(0x30000000) > 0
    assert decode_volume(0) == 0.0               # 只有 0 才归零
