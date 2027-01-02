#!/usr/bin/env python3
"""rec_voice.py の進行を、模擬の音で確かめる。マイクも画面も使わない。数十秒。"""
import math, random, tempfile, wave
from pathlib import Path
import rec_voice as R
class Fake(R.Store):
    """10msずつ進む。言葉が出たら、決めた遅れで声の代わりの音を鳴らす。howで失敗を起こす"""
    def __init__(s, noise=30): super().__init__(); s.g = random.Random(1); s.noise = noise; s.ev = []
    def step(s):
        n = len(s.a); v = []
        for i in range(n, n + 160): x = s.g.gauss(0, s.noise); x += sum(A * math.sin(i * .2) for a, b, A in s.ev if a <= i < b); v.append(max(-32768, min(32767, round(x))))
        s.feed(R.array.array('h', v).tobytes())
def run(s, how=lambda w, t, k: (.4, .7, 4000), limit=120000, stop=lambda s: False):
    last = None; k = 0
    for _ in range(limit):
        s.src.step(); s.tick()
        if s.state == 'rec' and s.item is not last:
            last = s.item; h = how(*s.item, k); k += 1
            if h: a = len(s.src.a) + int(h[0] * 16000); s.src.ev = [(a, a + int(h[1] * 16000), h[2])]
        elif s.state != 'rec': last = None
        if s.state == 'done' or stop(s): return k
        if s.state == 'ready': s.key('space')
    raise AssertionError('終わらない')
def new(takes, **k): R.OUT = Path(tempfile.mkdtemp()); return R.Session(Fake(**k), 'a', takes, 1)
def t_all(): s = new(2); k = run(s); assert k == 20 and s.left() == 0 and len(s.have()) == 20 and s.bad == 0; w = wave.open(str(R.OUT / 'a/saisei_01.wav')); assert w.getframerate() == 16000 and 1.5 < w.getnframes() / 16000 < 2.6; return f'20個、1語あたり{len(s.src.a) / 16000 / 20:.1f}秒'
def t_retry():
    bad = {0: None, 1: (.4, .7, 40000), 2: (.4, .7, 90), 3: (.0, .7, 4000), 4: (.4, 3.5, 4000)}; s = new(1); seen = []; f = s.finish; s.finish = lambda *a: (f(*a), seen.append(s.show[1])); k = run(s, lambda w, t, k: bad.get(k, (.4, .7, 4000))); assert k == 16 and s.bad == 6 and s.left() == 0, (k, s.bad, seen); return "失敗を録り直し(最後は、前の長い音が残っていた分): " + " / ".join(x for x in seen if x != "録れました")
def t_resume(): s = new(2); run(s, stop=lambda s: s.saved == 7); q = R.Session(Fake(), 'a', 3, 2); assert q.left() == 23; k = run(q); assert k == 23 and q.left() == 0; return '7個の後から、3回ずつに増やして23個'
def t_undo():
    s = new(1); run(s, stop=lambda s: s.saved == 4); f, it = s.hist[-1]; s.key('undo'); assert not f.exists() and s.queue[0] == it and s.state == 'ready'; run(s); assert s.left() == 0; s.key('undo'); assert s.left() == 1; run(s); assert s.left() == 0; return '途中と、終わった後'
def t_pause(): s = new(1); run(s, stop=lambda s: s.state == 'rec'); it = s.item; s.key('space'); s.tick(); assert s.state == 'pause' and it in s.queue; s.key('space'); run(s); assert s.left() == 0 and len(s.have()) == 10; return '言葉の途中で休憩'
def t_noisy(): s = new(1, noise=1000); run(s, stop=lambda s: s.bad >= 3); assert not s.saved; return '周りがうるさいときは保存しない'
def t_order():                                       # 同じ言葉が続かない
    s = new(6); o = []; f = s.finish; s.finish = lambda *a: (o.append(s.item[0]), f(*a)); run(s); assert len(o) == 60 and all(a != b for a, b in zip(o, o[1:])); return '60個'
def t_words():                                       # 言葉の順番を変えたり足したりしても、録音済みのものを正しく数える。同じ名前の古い形式(番号)も読める
    s = new(1); run(s); old = R.WORDS[:], R.LABEL[:]; (R.OUT / 'a/start_00.wav').rename(R.OUT / 'a/2_00.wav'); l = R.OUT / 'a/log.jsonl'; l.write_text(l.read_text(encoding='utf-8').replace('start_00.wav', '2_00.wav'), encoding='utf-8')
    try: R.WORDS.insert(3, 'ミュート'); R.LABEL.insert(3, 'mute'); R.WORDS.reverse(); R.LABEL.reverse(); q = R.Session(Fake(), 'a', 1, 2); assert q.left() == 1 and R.WORDS[q.queue[0][0]] == 'ミュート'; run(q); assert q.left() == 0
    finally: R.WORDS[:], R.LABEL[:] = old
    return '増えた1語だけを録る'
def t_back(): R.OUT = Path(tempfile.mkdtemp()); s = R.Store(); s.feed(bytes(2 * 16000 * 130)); s.gap = 0; n = R.back('tv', 2.1, s); q = sorted((R.OUT / 'back').glob('*.wav')); assert n == 130 * 16000 and [wave.open(str(p)).getnframes() for p in q] == [960000, 960000, 160000]; return '1分ごとに3個'
if __name__ == '__main__':
    for k, f in [(k, f) for k, f in globals().items() if k.startswith('t_')]: print('合格', k[2:], f())
