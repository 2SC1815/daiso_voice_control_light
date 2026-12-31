#!/usr/bin/env python3
"""参照リポジトリを refs/ に、動作を確かめた版で取得する。 使い方: python tools/setup_refs.py [名前 ...]"""
import subprocess, sys
from pathlib import Path
REFS = {
    'jl-uboot-tool': ('https://github.com/kagaimiq/jl-uboot-tool', 'adb3f18'),
    'pi32v2-isa': ('https://github.com/jvitkauskas/pi32v2-isa', 'afcf24b'),
}
root = Path(__file__).resolve().parent.parent / 'refs'; root.mkdir(exist_ok=True)
for n in sys.argv[1:] or REFS:
    url, rev = REFS[n]; d = root / n
    if not d.exists(): subprocess.run(['git', 'clone', url, str(d)], check=True)
    subprocess.run(['git', '-C', str(d), 'checkout', '-q', rev], check=True); print('OK', n, rev)
