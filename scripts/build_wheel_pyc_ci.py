# -*- coding: utf-8 -*-
"""build_wheel_pyc_ci.py — CI 构建入口（SDK-only wheel，无 core 源码）。

CI 环境不含 CORE 实现源码（本仓只含 SDK）。本脚本产出 SDK-only wheel
并用同一份校验器（build_lib.verify_artifacts）核验「构建流程 + 清单逻辑」；
正式发版 wheel 由维护者在本地按目标 Python 版本各构建一份（有 core 构建源）
后上传。

用法：python scripts/build_wheel_pyc_ci.py [--out dist]
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_lib as lib  # noqa: E402

ROOT = lib.ROOT


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "dist"))
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stage = ROOT / "stage_ci_wheel"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    shutil.copytree(ROOT / "src" / "tdxlocal", stage / "src" / "tdxlocal")
    for meta in ("README.md", "LICENSE", "LICENSE-core", "NOTICE"):
        if (ROOT / meta).is_file():
            shutil.copy2(ROOT / meta, stage / meta)
    (stage / "pyproject.toml").write_text(
        lib.render_pyproject(ROOT, kind="ci"), encoding="utf-8")
    subprocess.run(
        [sys.executable, "-m", "pip", "wheel", "--no-deps",
         "--no-build-isolation", "-w", str(out), "."],
        cwd=stage, check=True)
    shutil.rmtree(stage, ignore_errors=True)
    wheels = sorted(out.glob("py_tdxlocal-*.whl"))
    assert wheels, "SDK wheel 未产出"
    whl = wheels[-1]
    rep = lib.verify_artifacts(whl, None, expect_core=False)
    print(json.dumps({k: rep[k] for k in ("wheel", "version", "ok", "sdk_py_count",
                                          "sdk_expected", "problems")}, ensure_ascii=False))
    if not rep["ok"]:
        return 1
    print(f"built {whl.name} (SDK-only; core joins at release build)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
