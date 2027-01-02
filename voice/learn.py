#!/usr/bin/env python3
"""音声コマンドの言葉を学習する。録音は先に tools/rec_voice.py で集めておく。使い方と応用は docs/voice.md
  python voice/learn.py synth                 words.txt の言葉を、Windowsの合成音声で作る(最初と、言葉を変えたとき。Windowsだけ)
  python voice/learn.py test                  録音の一部を試験用に取り分けて学習し、成績を表示する
  python voice/learn.py train                 録音をすべて使って学習し、voice/my_model.npz を作る
  python voice/learn.py eval 重み.npz         取り分けた録音で測り直す(test の結果にだけ意味がある)
  python voice/learn.py wav 重み.npz 録音.wav  録音(16kHz、モノラル)の中で、いつ何に反応するかを表示する
共通の指定:
  --words voice/my_words.txt    言葉の設定を変える        --width 32    ネットの幅。大きいほど正確で、重くなる
  --epochs 10                   学習の周回数              --out 名前.npz 結果の置き場所
合成音声がなくても学習できるが、似た言葉や別の人の声への強さは、録音だけで決まる。"""
import argparse, hashlib, json, os, subprocess, sys, time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
here = Path(__file__).resolve().parent; root = here.parent; sys.path.insert(0, str(here))
if __name__ == '__main__':                                   # 並列に動く側にも伝わるように、読み込む前に環境変数へ入れる
    os.environ.setdefault('OPENBLAS_NUM_THREADS', '4')
    for i, a in enumerate(sys.argv[:-1]):
        if a == '--words': os.environ['VOICE_WORDS'] = str(Path(sys.argv[i + 1]).resolve())
import numpy as np, soundfile as sf
from scipy.signal import fftconvolve, lfilter
import net, words
from feat import mfcc
W = words.load(); K, NC = W.K, W.NC; ALL = W.spoken + W.other + W.unseen; SEEN = K + len(W.other)      # SEEN から後ろの言葉は、学習に使わない
REC, WORK = root / 'recordings', root / 'recordings/work'; SYNTH = WORK / 'synth'
SEC = 16000; LEN = 24000                                     # 学習に使う1件の長さ(1.5秒)
RP = [(r, p) for r in (-3, 0, 3) for p in (-8, 0, 8)]        # 合成音声の速さと高さ
tag = lambda w: hashlib.md5(w.encode()).hexdigest()[:10]     # 言葉ごとのファイル名。並べ替えても、作った音声をそのまま使える
workers = lambda: min(6, os.cpu_count() or 1)

# ---- 音に付けるばらつき ----
def color(g, n, kind):
    """雑音。0=白色、1と2=低い音が強いもの"""
    w = g.standard_normal(n + 200).astype(np.float32)
    if kind == 1: w = lfilter([.05, .05], [1, -.9], w)
    if kind == 2: w = lfilter([.02], [1, -.98], w)
    return (w[200:] / w.std()).astype(np.float32)
def vary(g, x):
    """速さと高さ、音質、残響を変える"""
    r = g.uniform(.87, 1.16); x = np.interp(np.arange(0, len(x) - 1, r), np.arange(len(x)), x).astype(np.float32)
    x = lfilter([1, g.uniform(-.7, .5)], [1], x)
    if g.random() < .6: n = int(g.uniform(.05, .3) * SEC); ir = g.standard_normal(n) * np.exp(-6 * np.arange(n) / n) * g.uniform(.02, .12); ir[0] = 1; x = fftconvolve(x, ir)
    return (x / np.abs(x).max()).astype(np.float32)
rms = lambda x: np.sqrt((x ** 2).mean())

# ---- 合成音声 ----
def voices(): return sorted({int(p.name.split('_')[0]) for p in SYNTH.glob('*.wav')}) if SYNTH.exists() else []
def synth():
    if sys.platform != 'win32': sys.exit('synth は、Windowsの合成音声を使うので、Windowsだけで動きます')
    SYNTH.mkdir(parents=True, exist_ok=True); run = lambda *a: ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(here / 'synth.ps1'), *map(str, a)]
    n = int(subprocess.run(run('-v', -1), check=True, capture_output=True).stdout)
    if not n: sys.exit('日本語の合成音声がありません。Windowsの設定の「時刻と言語」→「音声認識」で、日本語の音声を追加してください')
    P = []
    for v in range(n):
        f = WORK / f'list{v}.txt'; todo = [w for w in ALL if not all((SYNTH / f'{v}_{tag(w)}_{r}_{p}.wav').exists() for r, p in RP)]; f.write_text(''.join(f'{tag(w)}\t{w}\n' for w in todo), encoding='utf-8')
        if todo: P.append(subprocess.Popen(run('-v', v, '-out', SYNTH, '-list', f)))
    if any([p.wait() for p in P]): sys.exit('合成音声を作れませんでした')
    print(f'合成音声 {n}人×{len(ALL)}語×{len(RP)}通り: {SYNTH}')
def spoken(v):
    """1人分の合成音声。{(言葉の番号, 速さ, 高さ): 音}"""
    o = {}
    for i, w in enumerate(ALL):
        for r, p in RP:
            f = SYNTH / f'{v}_{tag(w)}_{r}_{p}.wav'
            if not f.exists(): raise SystemExit(f'「{w}」の合成音声がありません。learn.py synth を実行してください')
            x, _ = sf.read(f, dtype='float32'); a = np.where(np.abs(x) > .01)[0]; o[i, r, p] = x[max(0, a[0] - 400):a[-1] + 800]
    return o
def from_synth(a):
    """合成音声から学習データを作る。戻り値: 特徴量、番号、元の言葉の番号"""
    v, seed = a; g = np.random.default_rng(1000 * v + seed); S = spoken(v); X, Y, I = [], [], []
    bab = np.zeros(SEC * 30, np.float32); ks = [k for k in S if K <= k[0] < SEEN] or list(S)          # 別の言葉をたくさん重ねた、ざわめき
    for _ in range(len(bab) // 1500): x = S[ks[g.integers(len(ks))]]; s = g.integers(0, len(bab) - len(x)); bab[s:s + len(x)] += x
    bab /= bab.std()
    def add(x, y, i):
        c = np.zeros(LEN, np.float32)
        if len(x) > LEN: s = g.integers(0, len(x) - LEN); x = x[s:s + LEN]
        s = g.integers(0, LEN - len(x) + 1); c[s:s + len(x)] = x; snr = g.uniform(8, 30); z = c[np.abs(c) > .05]; lv = rms(z) if len(z) > 100 else .15
        k = g.integers(0, 4); n = color(g, LEN, k) if k < 3 else bab[g.integers(0, len(bab) - LEN):][:LEN]; c = c + n * lv * 10 ** (-snr / 20)
        X.append(mfcc(np.clip(c * 10 ** g.uniform(-1.6, -.25) * 32767 / max(1, np.abs(c).max()), -32768, 32767).astype(np.int16)).astype(np.int32)); Y.append(y); I.append(i)
    for (i, r, p) in S:
        for _ in range(5 if i < K else 1):
            x = vary(g, S[i, r, p]); add(x, min(i, K), i)
            if i < K and g.random() < .2: h = int(len(x) * g.uniform(.3, .5)); add(x[:h] if g.random() < .5 else x[-h:], K, -1)      # 言葉の一部だけなら、反応しない
    for _ in range(40): add(np.zeros(1, np.float32), K + 1, -1)
    return np.array(X), np.array(Y), np.array(I)

# ---- 録音 ----
def clips():
    """録音した言葉。[(言葉の番号, 何回目, 前後に少し余裕を付けた音, 前の静かな部分, その人が録った回数)]"""
    o = []
    for d in sorted(x for x in REC.glob('*') if x.is_dir() and x.name != 'back' and (x / 'log.jsonl').exists()):
        q = {j['file']: j for j in map(json.loads, open(d / 'log.jsonl', encoding='utf-8'))}; q = [(W.spoken.index(j['word']), int(Path(f).stem.rsplit('_', 1)[1]), d / f, j) for f, j in q.items() if j['word'] in W.spoken and (d / f).exists()]; n = max([a[1] + 1 for a in q], default=0)
        for w, t, f, j in sorted(q, key=lambda a: a[:2]): x, _ = sf.read(f, dtype='float32'); x -= x.mean(); o.append((w, t, x[max(0, int((j['start'] - .1) * SEC)):int((j['end'] + .2) * SEC)], x[:int((j['start'] - .15) * SEC)], n))
    return o
def held(t, n):
    """試験用に取り分ける回か。nは録音した回数。20回なら 11,12,14,16,18,19 回目(0から数える)"""
    return t >= n / 2 and t % 10 in (1, 2, 4, 6, 8, 9)
def back(part):
    """周りの音。part: 0=学習用(前の2/3)、1=試験用(後ろの1/3)"""
    o = []
    for name in sorted({p.name.rsplit('_', 3)[0] for p in (REC / 'back').glob('*.wav')}): f = sorted((REC / 'back').glob(f'{name}_*.wav')); n = len(f) * 2 // 3; o += f[n:] if part else f[:n]
    return np.concatenate([sf.read(p, dtype='float32')[0] for p in o]) if o else np.zeros(0, np.float32)
def quiet(g, C, n):
    """声の前の静かな部分をつないで、部屋の音を作る"""
    o = []; m = 0
    while m < n: q = C[g.integers(len(C))][3]; o.append(q); m += len(q)
    return np.concatenate(o)[:n]
def from_rec(a):
    """録音から学習データを作る"""
    full, seed = a; g = np.random.default_rng(500 + seed); C = [c for c in clips() if full or not held(c[1], c[4])]; B = np.concatenate([back(0), back(1)]) if full else back(0); X, Y = [], []
    def add(x, y): X.append(mfcc(np.clip(x * 10 ** g.uniform(-.7, .45) * 32767, -32768, 32767).astype(np.int16)).astype(np.int32)); Y.append(y)
    def put(x, loud):                                        # 言葉を、部屋の音か周りの音の中に置く
        c = quiet(g, C, LEN).copy(); s = g.integers(0, LEN - len(x) + 1) if len(x) <= LEN else 0; x = x[:LEN]; c[s:s + len(x)] += x; u = g.random()
        if u < .5: i = g.integers(0, len(B) - LEN); b = B[i:i + LEN]; c += b / (rms(b) + 1e-6) * loud * 10 ** (-g.uniform(3, 25) / 20)
        elif u < .6: c += color(g, LEN, g.integers(3)) * loud * 10 ** (-g.uniform(8, 25) / 20)
        return c
    for w, _, x, _, _ in C:
        z = np.abs(x); loud = rms(x[z > z.max() * .1])
        for _ in range(15):
            y = vary(g, x); y = y * np.abs(x).max(); add(put(y, loud), w)
            if g.random() < .2: h = int(len(y) * g.uniform(.3, .5)); add(put(y[:h] if g.random() < .5 else y[-h:], loud), K)
    for _ in range(2400 if full else 1800): i = g.integers(0, len(B) - LEN); add(B[i:i + LEN], K)
    for _ in range(60): add(quiet(g, C, LEN), K + 1)
    return np.array(X), np.array(Y)

# ---- 学習と測定 ----
def dataset(full):
    """戻り値: 特徴量、番号、知らない言葉の特徴量(試験用)"""
    C = clips(); V = voices(); n = np.bincount([c[0] for c in C], minlength=K) if C else np.zeros(K, int); sec = len(back(0)) / SEC
    if not C or sec < 60: sys.exit('録音が足りません。tools/rec_voice.py で、言葉(words)と周りの音(back。3分以上)を録ってください')
    if not full and max(c[1] for c in C) < 4: sys.exit('test には、言葉ごとに5回以上の録音が必要です')
    print('録音:', ' '.join(f'{w}={k}' for w, k in zip(W.spoken, n)), f'周りの音(学習用){sec / 60:.0f}分 / 合成音声: {len(V)}人')
    none = [w for w, k in zip(W.spoken, n) if not k]
    if none and not V: sys.exit(f'録音も合成音声もない言葉: {none}')
    if none: print('注意: 録音がなく、合成音声だけで学習する言葉:', none)
    if not V: print('注意: 合成音声がないので、録音だけで学習します')
    with ProcessPoolExecutor(workers()) as ex: S = [ex.submit(from_synth, (v, s)) for v in V for s in range(4)]; R = [ex.submit(from_rec, (full, s)) for s in range(4)]; S, R = [f.result() for f in S], [f.result() for f in R]
    keep = [s[2] < SEEN for s in S]; X = np.concatenate([s[0][k] for s, k in zip(S, keep)] + [r[0] for r in R]); Y = np.concatenate([s[1][k] for s, k in zip(S, keep)] + [r[1] for r in R])
    return X, Y, np.concatenate([s[0][~k] for s, k in zip(S, keep)]) if S else X[:0]
def feats(x): x = np.clip(x * 32767, -32768, 32767).astype(np.int16); n = (len(x) - 512) // 320 + 1; return np.concatenate([mfcc(x[i * 320:min(i + 3000, n) * 320 + 192]) for i in range(0, n, 3000)])
def talk(C, B, lvl, seed=5):
    """試験用の続いた音。ウェイクワード、0.1〜1秒の間、コマンド。lvlは周りの音の倍率(0なら静かな部屋)。戻り値: 音、[(言葉の番号, 始まり, 終わり)]"""
    g = np.random.default_rng(seed); wk = [c for c in C if c[0] == 0]; cm = [c for c in C if c[0]] * 3; g.shuffle(ix := list(range(len(cm)))); x, lab, t = [], [], 0
    def put(w): nonlocal t; x.append(w); t += len(w)
    for i in ix: w, _, y, *_ = cm[i]; put(quiet(g, C, int(g.uniform(2, 3) * SEC))); a = t; put(wk[g.integers(len(wk))][2]); put(quiet(g, C, int(g.uniform(.1, 1) * SEC))); put(y); lab.append((w, a, t))
    put(quiet(g, C, 6 * SEC)); x = np.concatenate(x); return x + np.resize(B, len(x)) * lvl, lab
def score(ev, lab):
    """(正しく動作, 起動せず, 取り違え, 起動したが無反応, 余分な起動と操作)"""
    used = set(); r = [0] * 5; find = lambda f, a, b: next((j for j, (t, c) in enumerate(ev) if f(c) and a + 3000 < t < b and j not in used), None)
    for w, a, e in lab:
        i, j = find(lambda c: c == 'W', a, e + SEC), find(lambda c: c != 'W', a, e + 2 * SEC); used |= {i, j} - {None}
        if j is not None: r[0 if ev[j][1] == W.key_of[w] else 2] += 1
        elif i is not None: r[3] += 1
        r[1] += i is None
    r[4] = len(ev) - len(used); return r
def measure(o, unseen=None):
    C = [c for c in clips() if held(c[1], c[4])]; B = back(1)
    if not {c[0] for c in C} >= {0} or len({c[0] for c in C}) < 2 or len(B) < SEC * 30: sys.exit('試験用の録音が足りません')
    R = [('静かな部屋', *talk(C, B, 0)), ('周りの音(録音時の-12dB)', *talk(C, B, .25)), ('周りの音(録音時の大きさ)', *talk(C, B, 1.)), (f'周りの音だけ{len(B) / SEC / 60:.0f}分', B, None)]
    with ProcessPoolExecutor(workers()) as ex: F = list(ex.map(feats, [r[1] for r in R]))
    print('\n取り分けた録音での成績。ウェイクワードの後に、コマンドを1つ言う')
    for tw, tc in ((.5, .6), (.3, .6), (.7, .6), (.5, .8)):
        print(f'しきい値: 起動{tw:.0%} コマンド{tc:.0%}' + ('(ライトの最初の設定)' if (tw, tc) == (.5, .6) else ''))
        for (name, _, lab), f in zip(R, F):
            ev = net.judge(net.probs(o, f), W.group, tw, tc)
            if lab is None: print(f'  {name}: 誤った起動{sum(c == "W" for _, c in ev)}回、誤った操作{sum(c != "W" for _, c in ev)}回')
            else: a, b, c, d, e = score(ev, lab); print(f'  {name}: 正しく動作 {a}/{len(lab)} ({a / len(lab):.0%}) 起動せず{b} 取り違え{c} 起動後に無反応{d} 余分{e}')
    if unseen is not None and len(unseen): z = net.qfwd(o, net.norm(unseen, o['N']))[:, 0].argmax(1); print(f'学習していない言葉(合成音声)を、登録した言葉と間違えた割合: {(z < K).mean():.0%}')
def load(f):
    o = dict(np.load(f)); m = words.Words(str(o['words']))
    if m.spoken != W.spoken: sys.exit(f'重みの言葉が、言葉の設定と違います: {m.spoken}')
    return o
def main():
    sys.stdout.reconfigure(line_buffering=True)
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); p.add_argument('mode', choices=['synth', 'test', 'train', 'eval', 'wav']); p.add_argument('files', nargs='*')
    p.add_argument('--words'); p.add_argument('--width', type=int, default=32); p.add_argument('--epochs', type=int, default=10); p.add_argument('--out'); a = p.parse_args(); t = time.time()
    if len(a.files) != {'eval': 1, 'wav': 2}.get(a.mode, 0): p.error('ファイルの数が違います')
    if a.width % 8 or not 8 <= a.width <= 64: p.error('幅は8〜64の、8の倍数にしてください')
    if a.mode == 'synth': return synth()
    if a.mode == 'eval': return measure(load(a.files[0]))
    if a.mode == 'wav':
        x, r = sf.read(a.files[1], dtype='float32'); o = load(a.files[0])
        if r != SEC or x.ndim > 1 or len(x) < SEC * 2: sys.exit('16kHz、モノラル、2秒以上の録音にしてください')
        for s, c in net.judge(net.probs(o, feats(x)), W.group): print(f'{s / SEC:7.2f}秒', '起動' if c == 'W' else W.keys[c][0])
        return
    full = a.mode == 'train'; out = Path(a.out or (here / 'my_model.npz' if full else WORK / 'test.npz')); X, Y, U = dataset(full); print(f'学習データ{len(Y)}件 {time.time() - t:.0f}秒', flush=True)
    o = net.train(X, Y, NC, a.width, a.epochs, 6 if full else 5); out.parent.mkdir(parents=True, exist_ok=True); np.savez(out, words=np.array(W.text), **o); print('保存:', out)
    if full: print(f'次は: python firmware/user_voicekey/make.py {os.path.relpath(out, root)}')
    else: measure(o, U)
if __name__ == '__main__': main()
