#!/usr/bin/env python3
"""ライトの計算が正しいかを、シミュレーターで調べる。ライトは使わない。make.py の後に実行する。約1分。
  python firmware/user_voicekey/verify.py      直前に make.py でビルドした重みを調べる
調べること: 特徴量と点数が、学習に使った計算(voice/feat.py、voice/net.py)と一致するか。聞き取りの判定が、成績の測定に使った手順(net.judge)と一致するか。
最後に検算値を表示する。ライトのCOMポートに命令 K を送って同じ値が返れば、ライトの上でも計算は正しい。認識の正確さ、マイクの音、計算の速さは調べられない。"""
import functools, re, struct, sys, tempfile, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
here = Path(__file__).resolve().parent; root = here.parent.parent; sys.path[:0] = [str(here), str(root / 'refs/pi32v2-isa/tools/llvm')]; import make, feat, net
CON, T2 = 0x1E2F40, 0x1E0604; SEC = 16000                     # A/D変換器の制御、48MHzのタイマー
def fast():
    """模擬器が命令ごとに調べ直す内容を覚えておく(結果は変わらない)"""
    import sim
    if hasattr(sim.check, 'slow_operands'): return
    sim.check.takes_state = functools.lru_cache(None)(sim.check.takes_state); f = sim.check.slow_operands = sim.check.operands; C = {}
    def operands(insn, raw):
        g = C.get(id(raw))                                     # rawは読み取り済みの命令。捨てられて番号が使い回されないように、一緒に持っておく
        if g is None or g[0] is not raw or g[1] is not insn: g = C[id(raw)] = raw, insn, f(insn, raw)
        return dict(g[2])
    sim.check.operands = operands
def built():
    """直前に make.py でビルドした重みと設定"""
    f = here / 'build/model.txt'
    if not f.exists(): sys.exit('先に make.py を実行してください')
    m, s = (f.read_text(encoding='utf-8') + '\n').split('\n')[:2]; return make.load(m, s or None)
class Bare:
    """USBを使わず、C言語の部分の app() だけを呼ぶ"""
    def __init__(s, o, w, *extra):
        import sim
        fast(); s.o, s.W = o, w; s.c = sim.CPU(); s.dir = tempfile.TemporaryDirectory(); make.blob(o, w, s.dir.name, extra); s.S = s.c.load_elf((Path(s.dir.name) / 'blob.elf').read_bytes()); m = s.c.mem
        s.w = lambda a, v: m.write(a, struct.pack('<I', v & 0xFFFFFFFF)); s.r = lambda a: int.from_bytes(m.read(a, 4), 'little'); a, b = (s.r(s.S['head'] + k) for k in (8, 12)); m.write(a, bytes(b - a)); s.app = s.r(s.S['head']); s.out = b''; s.n = 0
        for x in (0x1E5040, 0x1E5048, 0x1E5080, 0x1E5088, CON, 0x1E2F54, 0x1E2F58, 0x13108, 0x1310C): s.w(x, 0)
        s.w(0x1E19E4, 0x032EF608); s.w(T2, 0); s.w(0x13020, 1); s.w(0x13110, 1); s.w(s.S['key_off'], 1)      # PCに認識され、COMポートが開いている。USBがないので、キーは送らない
    def put(s, n, v, t): s.c.mem.write(s.S[n], np.ascontiguousarray(np.asarray(v).astype(t)).tobytes())
    def get(s, n, t, size): return np.frombuffer(s.c.mem.read(s.S[n], size), t)
    def call(s, got=True):
        c = s.c; s.w(CON, 0x80 if got else 0); c.sp = 0x13800; c.rets = 0x1E00200; c.pc = s.app
        while c.pc != 0x1E00200: c.step(); s.n += 1
        n = s.r(0x1310C)
        if n: s.out += c.mem.read(s.r(0x13108), n); s.w(0x1310C, 0)
    def flush(s):
        while True:
            n = len(s.out); s.call(False)
            if len(s.out) == n: return s.out.decode()
def calc(o, w, q, f):
    """16kHzの音 q の、f番目(奇数)の枠の計算を照合する。それまでの状態は、PCの計算で入れておく"""
    X = feat.mfcc(q); C, NC = o['fc'].shape; Z = net.norm(X, o['N']); tr = []; s = net.qfwd(o, Z[None, f % 2:f + 1][:, (f + 1 - f % 2) % 2:], tr)[0, -1]; b = Bare(o, w); b.call(False); h = np.zeros((4, 3, 5, C)); p = tr[4][0].sum(1); r = np.zeros((25, C)); r[1:] = p[-25:-1]
    for l in range(4): h[l, 1:] = tr[l][0, -3:-1]
    b.put('hist', h, 'i1'); b.put('ring', r, 'i2'); b.put('sum', r.sum(0), 'i4'); g = np.zeros((10, 10)); g[1:] = Z[f - 9:f]; b.put('feat', g, 'i1'); b.put('frames', 99, 'i4'); b.put('steps', 60, 'i4')
    b.put('pcm', np.concatenate([np.zeros(320), q[f * 320:f * 320 + 192]]), 'i2'); b.c.mem.write(0x14000 + 640, q[f * 320 + 192:f * 320 + 512].tobytes()); b.w(0x1E2F54, 320); n = b.n; b.call()
    assert (b.get('mfcc', 'i4', 40) == X[f]).all() and (b.get('feat', 'i1', 100)[90:] == Z[f]).all(), '特徴量が違う'; got = b.get('score', 'i4', 4 * NC); assert (got == s).all(), f'点数が違う {got} {s}'
    pr = net.softmax(s[None] * o['scale'])[0]; ph = b.get('ph', 'u2', 6 * NC).reshape(3, NC)[0] / 32768; assert abs(ph - pr).max() < .01, ('確率が違う', ph, pr); return f'特徴量と{NC}個の点数が一致。{b.n - n}命令'
def decide(o, w, q):
    """点数の列 q を順に与え、起動と操作が、PCの手順と同じ時刻、同じ内容になるかを照合する"""
    NC = w.NC; n = min(len(q) - 2, 600, 0x7FF0 // (4 * NC) - 35); q = q[:n + 2]; p = net.softmax(q * o['scale']); p = (p[2:] + p[1:-1] + p[:-2]) / 3; want = [((t - 24000) // 640 - 2 + 35, c) for t, c in net.judge(p, w.group)]
    b = Bare(o, w, '-DKWS_FAKE=0'); m = np.zeros((33 + len(q), NC), 'i4'); m[32:-1] = q; b.c.mem.write(0x28000, m.tobytes()[:0x7FF0]); act = [k[0].replace('_', ' ') for k in w.keys]
    for i in range(2 * (35 + n) + 7): b.w(T2, b.r(T2) + 960000); b.call()
    got = []
    for l in b.flush().splitlines():
        z = re.match(r'\[ *(\d+)\.(\d\d)\] \* (.*)', l)
        if z and z[3] != 'timeout': got.append((round((int(z[1]) * 100 + int(z[2])) / 2 - 8) // 2, act.index(z[3].split('-> ')[1]) if '-> ' in z[3] else 'W'))
    want = [v for v in want if v[0] < 35 + n - 1]; got = [v for v in got if v[0] < 35 + n - 1]; assert got == want and len(want) >= 2, (got, want); return f'{n * .04:.0f}秒分。起動{sum(c == "W" for _, c in want)}回と操作{sum(c != "W" for _, c in want)}回が一致'
def kvalue(o, w):
    """命令 K の検算値。特徴量は、PCの計算とも照合する"""
    b = Bare(o, w); b.call(False); b.put('cmd', [75], 'u1'); b.put('cn', 1, 'u1'); b.put('ready', 1, 'u1'); z = re.search(r'K ([0-9A-F]{8}) ', b.flush())[1]; r = 1
    for n in range(2):
        q = []
        for i in range(512): r = (r * 1664525 + 1013904223) & 0xFFFFFFFF; q.append((r - (r >> 31 << 32)) >> (17 + n % 4))
    assert (b.get('mfcc', 'i4', 40) == feat.mfcc(np.array(q, np.int16))[0]).all(), '特徴量が違う'; return z
def sound(seed):
    """照合に使う、高さと大きさが変わり続ける音(4秒)"""
    g = np.random.default_rng(seed); t = np.arange(SEC * 4); a = np.exp(np.interp(t, np.arange(0, SEC * 4 + 1, 2000), g.uniform(3, 10, 33))); f = np.interp(t, np.arange(0, SEC * 4 + 1, 2000), g.uniform(100, 3500, 33)); return np.clip(a * (.6 * np.sin(2 * np.pi * np.cumsum(f) / SEC) + .2 * g.standard_normal(len(t))), -32768, 32767).astype(np.int16)
def points(o, w, seed):
    """照合に使う点数の列。ウェイクワードとコマンドが、ときどき高くなる"""
    g = np.random.default_rng(seed); q = np.zeros((500, w.NC)); i = 10; hi = 6 / o['scale']; q[:, w.K:] = hi * .5; k = 0
    while i < 480: c = 0 if k % 3 == 0 else int(g.integers(1, w.K)); n = int(g.integers(4, 16)); q[i:i + n, c] = hi * g.uniform(.6, 1.5); i += n + int(g.integers(3, 40)); k += 1
    return np.round(q + g.standard_normal(q.shape) * hi * .15).astype(np.int64)
def job(a):
    k, s = a; o, w = built()
    return calc(o, w, sound(s), 101 + 30 * s) if k == 'calc' else decide(o, w, points(o, w, s)) if k == 'decide' else kvalue(o, w)
if __name__ == '__main__':
    t = time.time(); built(); J = [('calc', 0), ('calc', 1), ('calc', 2), ('decide', 0), ('decide', 1), ('k', 0)]
    with ProcessPoolExecutor(6) as ex:
        R = [ex.submit(job, j) for j in J]; bad = 0
        for (k, s), r in zip(J, R):
            try: x = r.result(); print('合格', {'calc': '計算', 'decide': '判定', 'k': '検算'}[k], x if k != 'k' else f'値は {x}', flush=True)
            except AssertionError as e: bad += 1; print('不合格', k, s, str(e)[:600], flush=True)
    print(f'{time.time() - t:.0f}秒'); print(f'ライトに書いた後、COMポートに K を送ると「K {x}」で始まる返事が来れば正常です') if not bad else None; sys.exit(bad > 0)
