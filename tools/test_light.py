#!/usr/bin/env python3
"""light.py を、模擬のライトで試す。実機にもPicoにも触らない。
使い方: python tools/test_light.py"""
import contextlib, io, random, struct, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import light as L
L.time.sleep = lambda s: None
class SCSIException(Exception): pass
def genuine(key, seed=1):
    """純正に似せた512KB。ヘッダの形とCRCだけは本物と同じ作り"""
    r = random.Random(seed); f = bytearray(r.randbytes(L.SIZE)); f[0x50000:0x7E000] = b'\xff' * 0x2E000; f[0x7F000:] = b'\xff' * 0x1000
    a = struct.pack('<HIIBBH16s', 7, 0x1E00120, 316336, 131, 255, 0, b'app_area_head\0\xff\xff'); b = struct.pack('<HHIIBBH16s', 1, 2, 288, 315184, 130, 255, 0, b'app.bin' + b'\0' + b'\xff' * 8)
    f[L.HEAD:L.HEAD + 64] = L.crypt(struct.pack('<H', L.crc(a)) + a + b, L.HEAD, key); return bytes(f)
class Light:
    """フラッシュの性質(消すと1、書くと1→0だけ)まで真似る。p: 1回の操作で故障する確率"""
    def __init__(self, flash, key, seed=0, p=0.0, dead=False): self.f, self.key, self.r, self.p, self.dead, self.touched, self.opens, self.swap = bytearray(flash), key, random.Random(seed), p, dead, set(), 0, None
class Dev:
    flash_id = 0x856013
    def __init__(self, li): self.li, self.key, self.ok = li, li.key, True; li.opens += 1
    def fail(self):
        x = self.li.r.random()
        if not self.ok or x < self.li.p / 2: raise SCSIException('Transfer failed')
        if x < self.li.p: self.ok = False; raise OSError('切断')
    def read(self, a, n):
        self.fail(); b = bytearray(self.li.f[a:a + n])
        if self.li.r.random() < self.li.p / 4: b[self.li.r.randrange(n)] ^= 1 << self.li.r.randrange(8)       # エラーを出さない化け
        return bytes(b)
    def erase(self, a):
        assert a % 4096 == 0; self.li.touched.add(a); self.fail()
        if not self.li.dead: self.li.f[a:a + 4096] = b'\xff' * 4096
    def write(self, a, b):
        self.li.touched |= {(a + i) & ~4095 for i in range(0, len(b), 256)}; cut = len(b)
        try: self.fail()
        except Exception: cut = self.li.r.randrange(len(b)); self.put(a, b[:cut]); raise                         # 途中まで書いて切れる
        self.put(a, b)
    def put(self, a, b):
        if not self.li.dead: self.li.f[a:a + len(b)] = bytes(x & y for x, y in zip(self.li.f[a:a + len(b)], b))
    def close(self): pass
KEY = 0x1234; N = [0, 0]
def go(name, li, f, want=None, ans='yes', err=None, touch=None, **k):
    """fを動かし、結果のフラッシュ、触ったセクタ、止まり方を確かめる"""
    o = io.StringIO(); got = None; before = bytes(li.f)
    with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(o):
        try: s = L.Session(None, lambda p, fresh: Dev(li)).connect(); f(L.Tool(s, out=d, ask=lambda q: ans, **k))
        except (L.Stop, L.Fail) as e: got = type(e)
        baks = [p.read_bytes() for p in Path(d).glob('*.bin')]
    ok = got == err and (want is None or bytes(li.f) == want) and (touch is None or li.touched <= set(touch)) and (not li.touched or baks == [before])      # 書いたなら、書く前のROMダンプが必ずある
    N[ok] += 1
    if not ok or '-v' in sys.argv: print('合格' if ok else '不合格', name, got, sorted(map(hex, li.touched))[:6], o.getvalue()[-600:] if not ok else '')
def main():
    g = genuine(KEY); L.BOOT_OK = {L.sha(g[:L.HEAD])}; code = L.RESIDENT.read_bytes(); inst = g[:0x1000] + L.resident(g, KEY) + g[0x2000:]; prog = random.Random(5).randbytes(9000); img = L.pack(prog, KEY, 'demo'); full = inst[:0x2000] + img + inst[0x2000 + len(img):]
    data = random.Random(6).randbytes(5000); W = lambda t: t.write(0x60010, data); wr = g[:0x60010] + data + g[0x60010 + 5000:]; user = range(0x2000, 0x7E000, 4096)
    assert L.crypt(inst[0x1220:0x2000], 0x1220, KEY)[:len(code)] == code and inst[:0x1220] == g[:0x1220] and L.head(inst, KEY); assert L.describe(g, KEY) == ('純正、またはブートローダーのないプログラム', None); assert L.describe(full, KEY) == ('ブートローダー(今の版)', 'demo 9000バイト CRC一致')
    go('installは0x01000だけ', Light(g, KEY), lambda t: t.install(), inst, touch=[0x1000]); go('2回目のinstallは書かない', Light(inst, KEY), lambda t: t.install(), inst, touch=[])
    go('app', Light(inst, KEY), lambda t: t.app(prog, 'demo'), full, touch=user); go('純正にはappを書かない', Light(g, KEY), lambda t: t.app(prog, 'demo'), g, err=L.Stop, touch=[]); go('大きすぎるapp', Light(inst, KEY), lambda t: t.app(bytes(0x7C000), 'x'), inst, err=L.Stop, touch=[])
    go('半端な番地のwrite', Light(g, KEY), W, wr, touch=[0x60000, 0x61000]); go('restoreは違う所だけ', Light(full, KEY), lambda t: t.restore(g), g, touch=[0x1000, 0x2000, 0x3000, 0x4000])
    for a, n in ((0, 4), (0x1FFF, 2), (0x7DFFF, 2), (0x7E000, 1), (-1, 1), (0x80000, 1)): go(f'守る場所へのwrite {a:#x}', Light(g, KEY), lambda t, a=a, n=n: t.write(a, bytes(n)), g, err=L.Stop, touch=[])
    go('no と答えた', Light(g, KEY), W, g, ans='no', err=L.Stop, touch=[]); go('空の答え', Light(g, KEY), W, g, ans='', err=L.Stop, touch=[]); go('dry-run', Light(g, KEY), W, g, dry=True, touch=[])
    go('別の鍵のROMダンプ', Light(g, KEY), lambda t: t.restore(genuine(0x1357)), g, err=L.Stop, touch=[]); go('記録の鍵が違うROMダンプ', Light(g, KEY), lambda t: t.restore(full, dict(key='0x1357', settings='')), g, err=L.Stop, touch=[]); go('短いROMダンプ', Light(g, KEY), lambda t: t.restore(g[:-1]), g, err=L.Stop, touch=[])
    x = genuine(KEY, 2); go('知らない起動プログラム', Light(x, KEY), lambda t: t.install(), x, err=L.Stop, touch=[]); y = bytearray(g); y[0x1130] ^= 1; y[0x1105] ^= 1; go('ヘッダが壊れている', Light(y, KEY), lambda t: t.install(), bytes(y), err=L.Stop, touch=[])
    go('書けないフラッシュ', Light(g, KEY, dead=True), W, g, err=L.Fail, touch=[0x60000, 0x61000])
    li = Light(g, KEY)
    def swap(t):                                      # 計画を示した後に、別のライトへ差し替わる
        def ask(q): li.key = 0x9999; t.s.close(); t.s.dev = Dev(li); t.s.dev.ok = False; return 'yes'
        t.ask = ask; W(t)
    go('途中で別のライトに替わる', li, swap, g, err=L.Fail)
    bad = 0; opens = 0
    for i in range(60):                               # 故障だらけでも、成功と言ったときは必ず正しく、範囲の外は変わらない
        li = Light(g, KEY, i, 0.06); f, w, t = [(lambda t: t.install(), inst, [0x1000]), (W, wr, [0x60000, 0x61000])][i % 2]; o = io.StringIO()
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(o):
            try: r = f(L.Tool(L.Session(None, lambda p, fresh: Dev(li)).connect(), out=d, yes=True)); ok = r and bytes(li.f) == w
            except L.Fail: ok = True; bad += 1        # あきらめるのは正しい
            except L.Stop: ok = not li.touched; bad += 1
        keep = all(li.f[a:a + 4096] == g[a:a + 4096] for a in range(0, L.SIZE, 4096) if a not in t); N[ok and keep] += 1; opens += li.opens
        if not (ok and keep): print('不合格 故障', i, o.getvalue()[-500:])
    print(f'合格{N[1]} 不合格{N[0]}(故障を入れた60回: 成功{60 - bad}、あきらめ{bad}、つなぎ直し{opens - 60}回)'); return N[0]
if __name__ == '__main__': sys.exit(main())
