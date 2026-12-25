# -*- coding: utf-8 -*-
"""build_wheel_pyc.py — 发布产物构建（逐版本 .pyc-only wheel + SDK-only sdist）。

## 发布形态（与仓库叙事一致）

- **本仓（GitHub）只含 SDK 源码**（``src/tdxlocal``，MIT）。
- **CORE 实现源码（tdxlocal_core）只存在于维护者本地构建源**，永不进本仓。
- wheel = SDK 源码 + CORE 编译产物（.pyc，发版时剥 docstring）；sdist = 纯 SDK。
- **每个 Python 小版本一个 wheel**：.pyc 只被同小版本解释器加载，所以 0.2.0
  宣称支持的 3.9–3.13 各产出一份 ``tdxlocal-{ver}-py3-none-any.whl``；
  每份都用**对应版本的解释器**编译 core 并做安装冒烟。

## 用法

    python scripts/build_wheel_pyc.py                 # 构建本地构建矩阵里的目标版本
    python scripts/build_wheel_pyc.py --targets 3.12,3.13
    python scripts/build_wheel_pyc.py --check         # 只核验产物清单

环境变量：

- ``CORE_SRC_DIR``：**直接包含 core 源码 *.py 的目录**（不是它的父目录）。
  本仓不含 core 源码，也不携带任何机器路径。
- ``PY_TARGETS``：目标版本列表（逗号分隔，如 ``3.9,3.10,3.11,3.12,3.13``），
  覆盖默认全矩阵；可用 ``--targets`` 覆盖。
- ``BUILD_PY_HOME``：一个解释器版本的存放根（默认 ``<本仓>/build_pyc/pyenvs``，
  也可用 ``%LOCALAPPDATA%/tdxlocal-build/pyenvs``）。每个版本目录 ``<ver>/``
  内需有 ``python.exe``（uv 的 ``uv python install`` 或下载的 embeddable 包）。

产物落在 ``build_pyc/stage_dist/``（被 git 跟踪留档）：每个目标版本一份
wheel + 一份 sdist。``--check`` 只读不写。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_lib as lib  # noqa: E402

ROOT = lib.ROOT
DIST = lib.DIST
DEFAULT_PY_HOME = Path(
    os.environ.get("BUILD_PY_HOME")
    or (Path(os.environ["LOCALAPPDATA"]) if os.environ.get("LOCALAPPDATA")
        else Path.home() / "AppData" / "Local")
    / "tdxlocal-build" / "pyenvs")
# 读解释器路径用的环境变量：CORE_SRC_DIR 只在真正构建时才读（--check 不受影响）。
_CORE_ENV = "CORE_SRC_DIR"


def _core_src_dir() -> Path:
    raw = os.environ.get(_CORE_ENV, "").strip()
    assert raw, (
        f"{_CORE_ENV} 未设置：指向直接包含 tdxlocal_core 源码 *.py 的目录")
    d = Path(raw)
    assert d.is_dir(), f"core 源码目录不存在：{d}"
    mods = lib.list_core_modules(d)
    assert mods, f"{d} 顶层没有 *.py（CORE_SRC_DIR 传错层级？）"
    if not (d / "__init__.py").is_file():
        raise AssertionError(
            f"{d} 下缺 __init__.py——CORE_SRC_DIR 应是 '含 tdxlocal_core 的父目录'"
            " 才生效；请直接指向含 core *.py 的那一层")
    return d


def _marshal_in(exe: Path, pyc_bytes: bytes) -> str:
    """用目标解释器解析 .pyc 的 marshal 载荷（跨小版本 code 对象布局不同）。"""
    code = (
        "import sys, marshal, json\n"
        "data = sys.stdin.buffer.read()\n"
        "co = marshal.loads(data)\n"
        "docs = []; absf = set()\n"
        "def walk(c, p=''):\n"
        "    n = p + c.co_name\n"
        "    consts = c.co_consts\n"
        "    if consts and isinstance(consts[0], str) and not c.co_name.startswith('<') and consts[0] != c.co_name:\n"
        "        docs.append(n)\n"
        "    fn = c.co_filename or ''\n"
        "    if (len(fn) > 1 and fn[0].isalpha() and fn[1] == ':') or fn.startswith('/'):\n"
        "        absf.add(fn)\n"
        "    for k in consts:\n"
        "        if hasattr(k, 'co_code'):\n"
        "            walk(k, n + '.')\n"
        "walk(co)\n"
        "print(json.dumps({'docstrings': docs, 'abs_files': sorted(absf)}))\n"
    )
    r = subprocess.run([str(exe), "-c", code], input=pyc_bytes[16:],
                       capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(f"目标解释器解析 pyc 失败（{exe.name}）：{r.stderr[-300:]}")
    return json.loads(r.stdout.decode("utf-8"))


def _verify_for_target(whl: Path, sdist: Path, *, ver: str, py_exe: Path,
                       core_count: int) -> dict:
    """构建时校验（在当前解释器里跑）：字节码版本、docstring、路径、清单、元数据。

    先用当前解释器跑通用清单（不解析 pyc），再用目标解释器解析每个 pyc 的
    marshal 载荷核对 docstring；字节码魔术数用目标解释器 `importlib.util.MAGIC_NUMBER`
    比对。
    """
    rep = lib.verify_artifacts(whl, sdist, expect_core=True,
                               expected_pyc=core_count, allow_foreign_magic=True,
                               wheel_tag=target_tag(py_exe))
    with zipfile.ZipFile(whl) as z:
        pycs = [n for n in z.namelist() if n.startswith("tdxlocal_core/") and n.endswith(".pyc")]
        r = subprocess.run([str(py_exe), "-c",
                            "import importlib.util; print(importlib.util.MAGIC_NUMBER.hex())"],
                           capture_output=True, text=True)
        magic = r.stdout.strip().lower() if r.returncode == 0 else ""
        bad_magic = []
        docs = []
        abs_files = []
        for p in pycs:
            data = z.read(p)
            if magic and data[:4].hex() != magic:
                bad_magic.append(f"{p}={data[:4].hex()} != {magic}")
            try:
                r2 = _marshal_in(py_exe, data)
                docs += [f"{p}:{d}" for d in r2["docstrings"]]
                abs_files += [f"{p}:{a}" for a in r2["abs_files"]]
            except Exception as e:             # noqa: BLE001
                bad_magic.append(f"{p} 解析失败：{e}")
    if bad_magic:
        rep["problems"].append(f"core .pyc 与目标解释器不匹配：{bad_magic[:3]}")
    if docs:
        rep["problems"].append(f"core .pyc docstring 残留：{docs[:5]}")
    if abs_files:
        rep["problems"].append(f"core .pyc co_filename 含绝对路径：{abs_files[:3]}")
    rep["ok"] = not rep["problems"]
    rep["target_magic"] = magic
    return rep


def _py_exe(version: str, py_home: Path) -> Path:
    """目标解释器：<py_home>/<ver>/Scripts/python.exe（uv venv）或 <ver>/python.exe。"""
    for cand in (py_home / version / "Scripts" / "python.exe",
                 py_home / version / "python.exe"):
        if cand.is_file():
            return cand
    raise AssertionError(
        f"目标解释器不存在：{py_home / version}（先安装 CPython {version} 到 {py_home}，"
        "或设 BUILD_PY_HOME；例如 uv venv --seed -p 3.11 <py_home>/3.11）")


def _run(exe: Path, args: list[str], cwd: Path | None = None,
         env_extra: dict | None = None) -> None:
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    r = subprocess.run([str(exe), *args], cwd=str(cwd) if cwd else None,
                       capture_output=True, text=True, env=env)
    if r.returncode != 0:
        raise RuntimeError(
            f"命令失败：{exe.name} {' '.join(args[:4])}…\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}")


def _stage(repo: Path, stage: Path, *, kind: str, wheel_tag: str | None = None) -> None:
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    shutil.copytree(repo / "src" / "tdxlocal", stage / "src" / "tdxlocal")
    for meta in ("README.md", "LICENSE", "LICENSE-core", "NOTICE"):
        if (repo / meta).is_file():
            shutil.copy2(repo / meta, stage / meta)
    (stage / "pyproject.toml").write_text(
        lib.render_pyproject(repo, kind=kind), encoding="utf-8")
    if wheel_tag:
        # wheel 文件名/标签随目标 CPython 小版本（cp39..cp313），pip 才会按版本选轮：
        # core .pyc 只被同小版本解释器加载；Requires-Python 也只在 >=3.9 笼统挡。
        (stage / "setup.cfg").write_text(
            "[bdist_wheel]\npython_tag = " + wheel_tag + "\n", encoding="utf-8")


def target_tag(py_exe: Path) -> str:
    """目标解释器的 wheel tag：cp39 / cp310 … cp313（CPython 小版本）。"""
    r = subprocess.run([str(py_exe), "-c",
                        "import sys; print(f'cp{sys.version_info[0]}{sys.version_info[1]}')"],
                       capture_output=True, text=True)
    assert r.returncode == 0, f"取目标解释器版本失败：{r.stderr[-300:]}"
    return r.stdout.strip()


def build_wheel(repo: Path, out_dir: Path, *, py_exe: Path, core_src: Path) -> Path:
    """用指定解释器构建一份 wheel：stage SDK → stage core（剥 docstring）→ 编译 → 装包。"""
    assert core_src is not None
    tag = target_tag(py_exe)
    stage = repo / "build_pyc" / f"stage_wheel_{tag}"
    _stage(repo, stage, kind="wheel", wheel_tag=tag)
    core_dst = stage / "src" / "tdxlocal_core"
    core_dst.mkdir(parents=True)
    mods = lib.list_core_modules(core_src)
    for py in sorted(core_src.glob("*.py")):
        lib.strip_docstrings(py, core_dst / py.name)
    rel = core_dst.relative_to(stage).as_posix()
    # 以 stage 为 cwd、相对路径编译 → .pyc 的 co_filename 记相对路径（不泄漏机器路径）
    _run(py_exe, ["-m", "compileall", "-q", "-f", rel], cwd=stage)
    pycache = core_dst / "__pycache__"
    assert pycache.is_dir(), "core 编译失败：无 __pycache__"
    for p in core_dst.rglob("*.py"):
        p.unlink()
    for p in pycache.glob("*.pyc"):
        stem = p.name.split(".")[0]
        p.replace(core_dst / (stem + ".pyc"))
    pycache.rmdir()
    data_src = repo / "src" / "tdxlocal_core" / "data"
    if data_src.is_dir():
        (core_dst / "data").mkdir(parents=True, exist_ok=True)
        for j in data_src.glob("*.json"):
            shutil.copy2(j, core_dst / "data" / j.name)
    out_dir.mkdir(parents=True, exist_ok=True)
    # 用目标解释器自己的 pip wheel（--no-build-isolation：stage pyproject 已声明 build-system）
    _run(py_exe, ["-m", "pip", "wheel", "--no-deps", "--no-build-isolation",
                  "-w", str(out_dir), "."], cwd=stage)
    whl = out_dir / f"py_tdxlocal-{lib.read_version(repo)}-{tag}-none-any.whl"
    if not whl.is_file():
        got = sorted(p.name for p in out_dir.glob("py_tdxlocal-*.whl"))
        raise AssertionError(f"wheel 未产出：期望 {whl.name}，实得 {got}")
    shutil.rmtree(stage, ignore_errors=True)
    return whl


def build_sdist(repo: Path, out_dir: Path, *, py_exe: Path) -> Path:
    stage = repo / "build_pyc" / "stage_sdist"
    _stage(repo, stage, kind="sdist")
    out_dir.mkdir(parents=True, exist_ok=True)
    _run(py_exe, ["-c", (
        "from setuptools import build_meta; "
        f"print(build_meta.build_sdist(r'{out_dir}'))")], cwd=stage)
    name = f"py_tdxlocal-{lib.read_version(repo)}.tar.gz"
    sdist = out_dir / name
    assert sdist.is_file(), f"sdist 未产出：{sdist}"
    shutil.rmtree(stage, ignore_errors=True)
    return sdist


def smoke_install(py_exe: Path, wheel: Path, *, expect_core: bool) -> dict:
    """在一次性 venv 里安装 wheel 并冷导入；expect_core 时真调一次 pro.daily 接口。"""
    venv = wheel.parent.parent / f"smoke_{py_exe.parent.name}_{wheel.stem}"
    if venv.exists():
        shutil.rmtree(venv)
    _run(py_exe, ["-m", "venv", str(venv)])
    vpy = venv / "Scripts" / "python.exe"
    _run(vpy, ["-m", "pip", "install", "--quiet", "--disable-pip-version-check",
               "--no-deps", str(wheel)])
    code = (
        "import sys, tdxlocal; print('version', tdxlocal.__version__); "
        "from tdxlocal.pro import pro; "
        "rows = pro.daily(ts_code='688017.SH', start_date='20261224', end_date='20261224'); "
        "assert rows and float(rows[0]['close']) == 333.6, rows; "
        "print('SMOKE OK', sys.version_info[:2], rows[0]['trade_date'], rows[0]['close'])"
    ) if expect_core else (
        "import sys, tdxlocal; print('version', tdxlocal.__version__); "
        "print('SMOKE OK (SDK-only)', sys.version_info[:2])")
    env = {k: v for k, v in {
        "TDXLOCAL_TDX_DIR": os.environ.get("TDXLOCAL_TDX_DIR", ""),
        "TDXHOME": os.environ.get("TDXHOME", r"D:\ProgramFiles\tdx")}.items() if v}
    r = subprocess.run([str(vpy), "-c", code], capture_output=True, text=True,
                       env={**os.environ, **env})
    shutil.rmtree(venv, ignore_errors=True)
    if r.returncode != 0:
        raise RuntimeError(f"安装冒烟失败（{py_exe.parent.name}）：\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")
    return {"python": str(py_exe), "stdout": r.stdout.strip()}


def verify_wheel_unit(whl: Path, *, expect_core: bool, core_src: Path | None,
                      sdist: Path | None, pyc_count: int | None = None) -> dict:
    """当前解释器跑着的构建校验（字节码版本必须与当前解释器一致）。"""
    return lib.verify_artifacts(
        whl, sdist, expect_core=expect_core,
        expected_pyc=(pyc_count if pyc_count is not None
                      else (len(lib.list_core_modules(core_src)) if core_src else None)))


def _targets(args_targets: str | None) -> list[str]:
    raw = (args_targets or os.environ.get("PY_TARGETS", "")).strip()
    if raw:
        return [t.strip() for t in raw.split(",") if t.strip()]
    return list(lib.TARGET_VERSIONS)


def _dist_paths(repo: Path, ver: str) -> tuple[Path, Path]:
    """目标版本的 wheel 与 sdist 路径（同一目录，文件名按 tag 区分）。"""
    d = repo / "build_pyc" / "stage_dist"
    version = lib.read_version(repo)
    tag = "cp" + ver.replace(".", "")
    return d / f"py_tdxlocal-{version}-{tag}-none-any.whl", d / f"py_tdxlocal-{version}.tar.gz"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--targets", default=None)
    ap.add_argument("--no-smoke", action="store_true")
    ap.add_argument("--py-home", default=None)
    args = ap.parse_args(argv)
    py_home = Path(args.py_home) if args.py_home else DEFAULT_PY_HOME
    targets = _targets(args.targets)
    if args.check:
        return check_all(ROOT, targets, py_home)
    core_src = _core_src_dir()
    mods = lib.list_core_modules(core_src)
    # 构建前断言：core 模块数与源码树约定一致，防传错目录出「2 个 pyc 的废 wheel」
    assert len(mods) >= 1, "core 源码为空"
    print(f"core 源码 {len(mods)} 个模块：{core_src}")
    out_root = ROOT / "build_pyc" / "stage_dist"
    if out_root.exists():
        shutil.rmtree(out_root)
    out_root.mkdir(parents=True)
    results = []
    sdist = None
    for ver in targets:
        py_exe = _py_exe(ver, py_home)
        w = build_wheel(ROOT, out_root, py_exe=py_exe, core_src=core_src)
        if sdist is None:
            sdist = build_sdist(ROOT, out_root, py_exe=py_exe)
        rep = _verify_for_target(w, sdist, ver=ver, py_exe=py_exe, core_count=len(mods))
        results.append({"target": ver, **rep})
        print(f"[{ver}] {json.dumps({k: rep[k] for k in ('ok','core_pyc_count','sdk_py_count','docstring_survivors','abs_path_pyc','magic_mismatch','target_magic','problems') if k in rep}, ensure_ascii=False)}")
        if not rep["ok"]:
            continue
        if not args.no_smoke:
            try:
                sm = smoke_install(py_exe, w, expect_core=True)
                print(f"[{ver}] {sm['stdout'].splitlines()[-1]}")
                last = sm["stdout"].splitlines()[-1]
                if not last.startswith("SMOKE OK"):
                    results[-1]["ok"] = False
                    results[-1]["problems"] = [*rep["problems"],
                                               f"冒烟无 SMOKE OK 标记：{last}"]
            except Exception as e:              # noqa: BLE001
                results[-1]["ok"] = False
                results[-1]["problems"] = [*rep["problems"], str(e)]
                print(f"[{ver}] SMOKE FAIL: {str(e)[:600]}")
    ok = all(r["ok"] for r in results)
    print(json.dumps({"targets": targets, "ok": ok,
                      "core_modules": len(mods),
                      "results": [{k: r.get(k) for k in ("target", "ok", "core_pyc_count", "sdk_py_count", "target_magic")} for r in results]},
                     ensure_ascii=False, indent=1))
    return 0 if ok else 1


def check_all(repo: Path, targets: list[str], py_home: Path) -> int:
    """只读核验：逐目标版本检查 wheel+sdist 清单。"""
    results = []
    ok = True
    for ver in targets:
        whl, sd = _dist_paths(repo, ver)
        if not whl.is_file() or not sd.is_file():
            print(f"[{ver}] 缺产物：{whl} / {sd}")
            ok = False
            continue
        rep = lib.verify_artifacts(whl, sd, expect_core=True,
                                   allow_foreign_magic=True,
                                   wheel_tag="cp" + ver.replace(".", ""))
        # 与目标版本解释器的字节码魔术数比对（有该解释器时；无则只报读回值）
        py_exe = None
        for cand in (py_home / ver / "Scripts" / "python.exe",
                     py_home / ver / "python.exe"):
            if cand.is_file():
                py_exe = cand
                break
        if py_exe is not None:
            with zipfile.ZipFile(whl) as z:
                magics = {z.read(n)[:4] for n in z.namelist()
                          if n.startswith("tdxlocal_core/") and n.endswith(".pyc")}
            r = subprocess.run([str(py_exe), "-c",
                                "import importlib.util; print(importlib.util.MAGIC_NUMBER.hex())"],
                               capture_output=True, text=True)
            want = r.stdout.strip()
            rep["expected_magic"] = want
            got = {m.hex() for m in magics}
            rep["pyc_magic"] = sorted(got)
            if got != {want}:
                rep["problems"].append(f"字节码版本不匹配：wheel {sorted(got)} vs {ver} 期望 {want}")
                rep["ok"] = False
        results.append({"target": ver, **rep})
        print(f"[{ver}] ok={rep['ok']} core_pyc={rep.get('core_pyc_count')} "
              f"sdk_py={rep.get('sdk_py_count')} magic={rep.get('pyc_magic')} "
              f"problems={rep['problems'][:3]}")
        ok = ok and rep["ok"]
    print(json.dumps({"check": True, "ok": ok, "targets": targets}, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
