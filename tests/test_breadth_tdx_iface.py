"""宽度本地源接口补全的判别测试（2026-11-09）。

回归锚点取 2026-11-06 实测：tushare 与通达信本地换手率 4 位小数全同。
测试只读本地 vipdoc / hq_cache，不联网。
"""
import pytest

from tdxlocal.pro import pro
from tdxlocal_core.blocks import read_zs_dat


@pytest.fixture(scope="module")
def zs_path():
    try:
        return pro.offline.roots.hq_cache / "block_zs.dat"
    except FileNotFoundError:               # 无通达信环境
        return None


def test_read_zs_dat_recovers_hs300(zs_path):
    """read_blocks 会漏掉名字带数字的沪深300，新解析器必须补回 300 只。"""
    if zs_path is None or not zs_path.is_file():
        pytest.skip("no tdx client hq_cache")
    d = {b.name: b.codes for b in read_zs_dat(zs_path)}
    assert "沪深300" in d
    assert len(d["沪深300"]) == 300
    assert len(set(d["沪深300"])) == 300
    assert "创业板指" in d and len(d["创业板指"]) == 100


def test_index_member_two_sources(zs_path):
    """沪深300 走本地指数板块、中证2000 走 zhb 盘后包，数量各自正确。"""
    if zs_path is None or not zs_path.is_file():
        pytest.skip("no tdx client hq_cache")
    assert len(pro.index_member("沪深300")) == 300
    assert len(pro.index_member("创业板指")) == 100
    members = pro.index_member("中证2000")
    if len(members) < 2000:
        pytest.skip(
            "缺 data/zsblock 日更缓存（中证2000 只在 zhb 盘后包）→ "
            f"回落客户端指数板块 {len(members)} 只（400 上限）")
    assert len(members) == 2000


def test_daily_basic_turnover_matches_tushare(zs_path):
    """换手率与股本列名/单位与 tushare 一致（000001.SZ @ 20261106 锚点）。"""
    if zs_path is None or not zs_path.is_file():
        pytest.skip("no tdx client hq_cache")
    row = pro.daily_basic("000001.SZ", trade_date="20261106")
    if not row:
        pytest.skip("no local daily for 20261106")
    r = row[0]
    assert set(r) >= {"ts_code", "trade_date", "turnover_rate", "float_share", "total_share"}
    assert abs(r["turnover_rate"] - 0.8453) < 1e-4
    assert abs(r["float_share"] - 1940568.4991) < 0.2


def test_adj_factor_shape(zs_path):
    """复权因子列名与 tushare 一致。"""
    if zs_path is None or not zs_path.is_file():
        pytest.skip("no tdx client hq_cache")
    r = pro.adj_factor("000001.SZ", trade_date="20261106")
    if not r:
        pytest.skip("no gbbq")
    assert set(r[0]) == {"ts_code", "trade_date", "adj_factor"}
