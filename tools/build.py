#!/usr/bin/env python3
"""アセンブリのファームをビルドし、code.bin を作る。
使い方: python tools/build.py firmware/user_breath/user_breath.s
前提: refs/pi32v2-isa（tools/setup_refs.py で取得）。リンカスクリプトは同じフォルダの app.ld。
.ram（RAMで動かす部分）があれば、.text の直後につなげる。"""
import subprocess, sys
from pathlib import Path
root = Path(__file__).resolve().parent.parent
LIMIT = {0x10000: 0xC80,          # RP2040からISPで送るもの。ROMのスタック(0x10CA0から下)の手前まで
         0x28000: 0x1100,         # 書き込みモード中にRAMで動かす試験用
         0x1E00120: 0xDE0,       # app.binの先頭（フラッシュ0x1220）。0x01000の1セクタに収まる上限
         0x1E00F20: 0x7BFE0}     # ユーザープログラム（フラッシュ0x2020）。0x7DFFFまで
def build(src, b):
    """srcをビルドし、(code.binの中身, ELFの中身) を返す。途中のファイルはbに置く"""
    src, b = Path(src).resolve(), Path(b); b.mkdir(exist_ok=True); ld = root / 'firmware' / src.parent.name / 'app.ld'
    if not ld.exists(): ld = src.parent / 'app.ld'
    o, elf = b / 'a.o', b / 'a.elf'
    run = lambda *a: subprocess.run([sys.executable, '-X', 'utf8', root / 'tools' / 'pi32.py', *map(str, a)], check=True)
    run('as', src, '-o', o); run('ld', '-T', ld, o, '-o', elf)
    sys.path.insert(0, str(root / 'refs' / 'pi32v2-isa')); from pi32v2isa.oracle import read_exec
    data = elf.read_bytes(); s = {x['name']: x for x in read_exec(data)['sections'] if x['name'] in ('.text', '.ram', '.data')}
    base = s['.text']['addr']; assert base in LIMIT, f'.text の番地 {base:#x} が想定と違う'
    code = s['.text']['data'] + (s['.ram']['data'] if '.ram' in s else b'') + (s['.data']['data'] if '.data' in s else b'')
    assert len(code) <= LIMIT[base], f'{len(code)}バイト。上限は{LIMIT[base]}バイト'
    return code, data
if __name__ == '__main__':
    src = Path(sys.argv[1]).resolve(); b = src.parent / 'build'; code, _ = build(src, b)
    (b / 'code.bin').write_bytes(code); print(b / 'code.bin', len(code), 'バイト')
