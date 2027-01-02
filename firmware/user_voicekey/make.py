#!/usr/bin/env python3
"""学習した重みと、言葉とキーの設定を埋め込んで、音声で操作するメディアキーをビルドする。先に tools/setup_c.py でCコンパイラを取得しておく。
  python firmware/user_voicekey/make.py                          公開している重み voice/model.npz を使う
  python firmware/user_voicekey/make.py voice/my_model.npz       自分で学習した重みを使う(言葉とキーの設定も、その中に入っている)
  python firmware/user_voicekey/make.py 重み.npz --words 設定.txt   学習し直さずに、キーの割り当てだけを変える"""
import argparse, subprocess, sys
from pathlib import Path
import numpy as np
here = Path(__file__).resolve().parent; root = here.parent.parent; sys.path[:0] = [str(root / 'voice'), str(root / 'tools')]; import feat, words
MODEL = root / 'voice/model.npz'; RAM = 0x10000                # RAM: blob.ld の大きさ
tool = lambda n: next((p for e in ('.exe', '') if (p := root / 'refs/pi32v2-llvm/bin' / (n + e)).exists()), None) or sys.exit('Cコンパイラがありません。先に python tools/setup_c.py を実行してください')
def load(model=MODEL, setting=None):
    """戻り値: (重み, 言葉とキーの設定)"""
    o = dict(np.load(model)); w = words.Words(str(o['words']))
    if setting:
        n = words.load(setting)
        if n.spoken != w.spoken: sys.exit(f'wake と cmd の言葉か順番が、重みと違います。言葉を変えるときは、学習し直してください: {w.spoken}')
        w = n
    return o, w
def header(o, w):
    """C言語の部分に埋め込む model.h"""
    C, NC = o['fc'].shape; assert NC == w.NC; L = range(4); q = lambda k, f, s: np.stack([f(o[f'{k}{l}{s}']) for l in L]); I = lambda x: x; s = lambda v: ', '.join(f'"{x}"' for x in v)
    a = [('int8_t', 'w_conv[10][4][CH]', o['conv']), ('int8_t', 'w_dw[LAYERS][3][3][CH]', q('dw', I, '')), ('int8_t', 'w_pw[LAYERS][CH][CH]', q('pw', lambda x: x.T, '')), ('int8_t', 'w_fc[NC][CH]', o['fc'].T), ('int32_t', 'conv_m[CH]', o['conv_m']), ('int32_t', 'conv_b[CH]', o['conv_b'])]
    a += [('int32_t', f'{k}_{x}[LAYERS][CH]', q(k, I, '_' + x)) for k in ('dw', 'pw') for x in 'mb'] + [('int32_t', 'fc_b[NC]', o['fcb']), ('int32_t', 'norm_mean[10]', o['N'][0]), ('int32_t', 'norm_mul[10]', o['N'][1]), ('int16_t', 'win[256]', feat.WINT), ('int16_t', 'tw[512]', feat.TW), ('int16_t', 'mel_w[257]', feat.MEL_W), ('int16_t', 'dct[10][40]', feat.DCT), ('uint8_t', 'mel_of[257]', feat.MEL_OF)]
    a += [('uint16_t', 'exp_tab[640]', np.round(32767 * np.exp(-(np.arange(640) + .5) / 64)))]; m = round(float(o['scale']) * 256 * 2 ** 24); assert 0 < m < 2 ** 31
    first = sum(not k[2] for k in w.keys)
    return f'''/* make.py が作ったもの。手で変えない */
#define CH {C}
#define WORDS {w.K}
#define NC {NC}
#define GROUPS {len(w.keys)}
#define FIRST_REPEAT {first}
#define WAKE_NAME "{w.label[0].upper()}"
#define WORD_NAMES {s(w.label)}
#define KEY_NAMES {s(k[0].replace('_', ' ') for k in w.keys)}
#define WORD_KEYS {', '.join(map(str, w.key_of))}
#define score_mul {m}
''' + ''.join(f'static const {t} {n} = {{{",".join(str(int(v)) for v in np.asarray(x).reshape(-1))}}};\n' for t, n, x in a)
def keys(w):
    """HIDの説明のうち、キーの部分"""
    n = len(w.keys); u = [f'0x09, {k[1]:#x}' if k[1] < 256 else f'0x0A, {k[1] & 255:#x}, {k[1] >> 8:#x}' for k in w.keys]
    return f'\t.byte 0x95, {n}\n' + ''.join(f'\t.byte {x}\n' for x in u) + '\t.byte 0x81, 0x02\n' + (f'\t.byte 0x95, {8 - n}, 0x81, 0x01\n' if n < 8 else '')
def blob(o, w, d, extra=()):
    """C言語の部分をビルドする"""
    d = Path(d); d.mkdir(exist_ok=True); (d / 'model.h').write_text(header(o, w), encoding='utf-8')
    r = subprocess.run([tool('clang'), '-mcpu=generic', '-O2', '-ffreestanding', '-Wall', '-Wextra', '-Werror', '-Wno-missing-braces', '-Wno-sign-compare', '-Wno-type-limits', '-Wno-tautological-compare', '-nostartfiles', '-nolibc', *extra, '-I', d, '-T', here / 'blob.ld', root / 'firmware/common_c/mem.c', here / 'app.c', '-o', d / 'blob.elf'], capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode: sys.exit('ビルドできません。' + ('RAMに入りません。ネットの幅か、言葉の数を減らしてください\n' if 'will not fit' in r.stderr or 'overflow' in r.stderr else '\n') + r.stderr[-1500:])
    subprocess.run([tool('llvm-objcopy'), '-O', 'binary', '-j', '.blob', d / 'blob.elf', d / 'blob.bin'], check=True); return (d / 'blob.bin').read_bytes()
def used(elf):
    """C言語の部分が使うRAMの大きさ"""
    sys.path.insert(0, str(root / 'refs/pi32v2-isa')); from pi32v2isa.oracle import read_exec
    return next(v for n, v, *_ in read_exec(Path(elf).read_bytes())['symbols'] if n == '__bss_end') - 0x18000
if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); p.add_argument('model', nargs='?', default=MODEL); p.add_argument('--words'); a = p.parse_args()
    import build; o, w = load(a.model, a.words); b = here / 'build'; n = len(blob(o, w, b)); src = b / 'user_voicekey.s'
    src.write_text((here / 'user_voicekey.s').read_text(encoding='utf-8').replace('BLOB_FILE', (b / 'blob.bin').as_posix()).replace('../common/', '../../common/').replace('"keys.inc"', f'"{(b / "keys.inc").as_posix()}"'), encoding='utf-8')
    (b / 'keys.inc').write_text(keys(w), encoding='utf-8'); (b / 'app.ld').write_text((here / 'app.ld').read_text(encoding='utf-8'), encoding='utf-8')
    code, _ = build.build(src, b); (b / 'code.bin').write_bytes(code); (b / 'model.txt').write_text(str(Path(a.model).resolve()) + '\n' + (str(Path(a.words).resolve()) if a.words else ''), encoding='utf-8')
    print(f'言葉: {" ".join(w.spoken)}'); print(b / 'code.bin', f'{len(code)}バイト。RAMは {RAM // 1024}KBのうち {used(b / "blob.elf") / 1024:.1f}KB。ネットの幅 {o["fc"].shape[0]}')
