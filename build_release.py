# -*- coding: utf-8 -*-
"""先跑回归测试，再打包，不添加任何哈希文件名。"""
import subprocess, sys, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FILES = ["merge.py", "clean_rules.py", "dedup_sites.py", "multi_filter.py", "test_autofix.py",
         "build_release.py", "policy.example.json", "source_bases.example.json", "sources.example.txt",
         "README_V10_1.md", ".github/workflows/publish.yml", "manual_sources/.gitkeep"]
subprocess.run([sys.executable, "-m", "unittest", "-q", "test_autofix"], cwd=ROOT, check=True)
out = ROOT / "TVBox_AutoMerge_V10_1.zip"
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for f in FILES:
        z.write(ROOT / f, f)
with zipfile.ZipFile(out) as z:
    assert z.testzip() is None
print("打包完成", out.name)
