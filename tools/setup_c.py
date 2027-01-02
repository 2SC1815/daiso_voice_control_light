#!/usr/bin/env python3
"""C言語のプログラムに使うコンパイラ(pi32v2-llvm)を取得し、SHA-256を確かめてから refs/pi32v2-llvm に展開する。システムには何もインストールしない。
使い方: python tools/setup_c.py [取得済みのファイル]"""
import hashlib, platform, shutil, sys, tarfile, tempfile, urllib.request, zipfile
from pathlib import Path
VER = '23.1.8-6'; URL = f'https://github.com/tidelands/pi32v2-llvm/releases/download/pi32v2-{VER}/'
FILES = {('Windows', 'AMD64'): ('windows-x64.zip', 'ffecb68173269e43ce3e621bd8c5d83652a426cc28772b2ba8dabb46464a9dd6'),
         ('Linux', 'x86_64'): ('linux-x64.tar.xz', '18573c12d80b9c94d69b5a977e6a1f971d8c79729eec958a7bf882fe6d35a983')}
def main():
    dst = Path(__file__).resolve().parent.parent / 'refs/pi32v2-llvm'
    if dst.exists(): print('取得済みです:', dst); return
    key = (platform.system(), platform.machine())
    if key not in FILES: sys.exit(f'{key} 用のファイルは登録していません')
    tail, want = FILES[key]; name = f'pi32v2-llvm-{VER}-{tail}'
    dst.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dst.parent) as t:
        f = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(t) / name
        if len(sys.argv) < 2: print('取得しています:', URL + name, flush=True); urllib.request.urlretrieve(URL + name, f)
        with f.open('rb') as h: got = hashlib.file_digest(h, 'sha256').hexdigest()
        if got != want: sys.exit(f'SHA-256が違うので、展開しません: {got}')
        out = Path(t) / 'x'
        if f.suffix == '.zip': zipfile.ZipFile(f).extractall(out)
        else: tarfile.open(f).extractall(out, filter='data')
        shutil.move(next(out.iterdir()), dst)
    print('OK', dst)
if __name__ == '__main__': main()
