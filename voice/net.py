"""小型のDS-CNN。学習、8ビットの整数への変換、整数での計算。numpyだけで動く。
入力は 74枠(約1.5秒)×特徴量10個。畳み込みの後、DS-CNN(縦横の畳み込み+1×1の畳み込み)を4段重ね、直近1秒を平均して言葉ごとの点数を出す。
qfwd() は firmware/user_voicekey/kws.c と同じ計算。片方を変えたら、もう片方も変えて verify.py で照合する"""
import time
import numpy as np
L, FQ, POOL = 4, 5, 25              # DS-CNNの段数、周波数方向の大きさ、平均する列の数(40ms×25=1秒)
class Net:
    def __init__(s, C, NC, g):
        s.C = C; f = lambda *a, n: (g.standard_normal(a) * np.sqrt(2 / n)).astype(np.float32); s.P = {'conv': f(40, C, n=40), 'fc': (g.standard_normal((C, NC)) * .05).astype(np.float32), 'fcb': np.zeros(NC, np.float32)}
        for l in range(L): s.P[f'dw{l}'] = f(3, 3, C, n=9); s.P[f'pw{l}'] = f(C, C, n=C)
        s.names = ['conv'] + [f'{k}{l}' for l in range(L) for k in ('dw', 'pw')]
        for n in s.names: s.P[n + '_g'] = np.ones(C, np.float32); s.P[n + '_b'] = np.zeros(C, np.float32)
        s.run = {n: [np.zeros(C, np.float32), np.ones(C, np.float32)] for n in s.names}; s.m = {k: [np.zeros_like(v), np.zeros_like(v)] for k, v in s.P.items()}; s.t = 0
    @staticmethod
    def patch(x):                                              # (B,T,10) -> (B,T2,5,40)
        x = np.pad(x, ((0, 0), (0, 0), (1, 1))); w = np.lib.stride_tricks.sliding_window_view(x, (10, 4), axis=(1, 2))[:, ::2, ::2]; return w.reshape(*w.shape[:3], 40)
    def bn(s, n, x, tr, c):
        if tr: mu = x.mean((0, 1, 2)); va = x.var((0, 1, 2)) + 1e-5; r = s.run[n]; r[0] = .95 * r[0] + .05 * mu; r[1] = .95 * r[1] + .05 * va
        else: mu, va = s.run[n]
        z = (x - mu) / np.sqrt(va); y = z * s.P[n + '_g'] + s.P[n + '_b']; k = y > 0; c[n] = (z, va, k); return y * k
    def fwd(s, x, tr=False, pool=True, probe=None):
        c = {}; p = s.patch(x); y = s.bn('conv', p @ s.P['conv'], tr, c); c['p'] = p
        if probe is not None: probe.append(y)
        for l in range(L):
            c[f'i{l}'] = y; T = y.shape[1] - 2; w = s.P[f'dw{l}']; z = np.zeros((y.shape[0], T, FQ, s.C), y.dtype)
            for t in range(3):
                h = y[:, t:T + t]; z += h * w[t, 1]; z[:, :, 1:] += h[:, :, :-1] * w[t, 0]; z[:, :, :-1] += h[:, :, 1:] * w[t, 2]
            y = s.bn(f'dw{l}', z, tr, c); c[f'q{l}'] = y
            if probe is not None: probe.append(y)
            y = s.bn(f'pw{l}', y @ s.P[f'pw{l}'], tr, c)
            if probe is not None: probe.append(y)
        c['sh'] = y.shape; e = y.mean((1, 2)); c['e'] = e; return e @ s.P['fc'] + s.P['fcb'], c
    def back(s, c, d):
        G = {}; N = d.shape[0]; G['fc'] = c['e'].T @ d; G['fcb'] = d.sum(0); sh = c['sh']; g = np.broadcast_to((d @ s.P['fc'].T)[:, None, None] / (sh[1] * sh[2]), sh)
        def bn(n, g):
            z, va, k = c[n]; g = g * k; G[n + '_g'] = (g * z).sum((0, 1, 2)); G[n + '_b'] = g.sum((0, 1, 2)); g = g * s.P[n + '_g']; M = z.shape[0] * z.shape[1] * z.shape[2]
            return (g - g.sum((0, 1, 2)) / M - z * ((g * z).sum((0, 1, 2)) / M)) / np.sqrt(va)
        f = lambda a: a.reshape(-1, a.shape[-1])
        for l in range(L)[::-1]:
            g = bn(f'pw{l}', g); G[f'pw{l}'] = f(c[f'q{l}']).T @ f(g); g = bn(f'dw{l}', (g @ s.P[f'pw{l}'].T)); y = c[f'i{l}']; w = s.P[f'dw{l}']; T = g.shape[1]; W = np.zeros_like(w); o = np.zeros_like(y); e = lambda a, b: np.einsum('btfc,btfc->c', a, b)
            for t in range(3):
                h = y[:, t:T + t]; W[t, 1] = e(g, h); W[t, 0] = e(g[:, :, 1:], h[:, :, :-1]); W[t, 2] = e(g[:, :, :-1], h[:, :, 1:]); q = o[:, t:T + t]; q += g * w[t, 1]; q[:, :, :-1] += g[:, :, 1:] * w[t, 0]; q[:, :, 1:] += g[:, :, :-1] * w[t, 2]
            G[f'dw{l}'] = W; g = o
        g = bn('conv', g); G['conv'] = f(c['p']).T @ f(g); return G
    def step(s, G, lr):
        s.t += 1
        for k, g in G.items():
            m = s.m[k]; m[0] = .9 * m[0] + .1 * g; m[1] = .999 * m[1] + .001 * g * g; s.P[k] = (s.P[k] - lr * (m[0] / (1 - .9 ** s.t)) / (np.sqrt(m[1] / (1 - .999 ** s.t)) + 1e-8) - (lr * 1e-3 * s.P[k] if k[-1] in '0123vc' and '_' not in k else 0)).astype(np.float32)
def softmax(z): e = np.exp(z - z.max(-1, keepdims=True)); return e / e.sum(-1, keepdims=True)
def quant(net, X):
    """8ビットの整数にする。中間の値は0〜127、重みは-127〜127(出力ごとの倍率)、掛け戻しは 32ビット×32ビット>>24"""
    pr = []; net.fwd(X, probe=pr); s_in = 1 / 32.; o = {}; hi = lambda y: max(np.quantile(y[::7], .9995), 1e-3) / 127      # 入力は 平均0、標準偏差32
    for n, y in zip(net.names, pr):
        w = net.P[n]; mu, va = net.run[n]; k = net.P[n + '_g'] / np.sqrt(va); w = w * k; b = net.P[n + '_b'] - mu * k; so = hi(y); sw = np.maximum(np.abs(w).reshape(-1, net.C).max(0), 1e-9) / 127
        m = np.round(s_in * sw / so * 2 ** 24); sw = m * so / s_in / 2 ** 24; sw = np.where(m < 1, 1, sw); o[n] = np.clip(np.round(w / sw), -127, 127).astype(np.int8); o[n + '_m'] = m.astype(np.int32); o[n + '_b'] = np.round(b / (s_in * sw)).clip(-2 ** 30, 2 ** 30).astype(np.int32); s_in = so
    w = net.P['fc']; sw = np.abs(w).max() / 127; o['fc'] = np.round(w / sw).astype(np.int8); sc = s_in * sw / 125; o['fcb'] = np.round(net.P['fcb'] / sc).astype(np.int32); o['scale'] = np.float64(sc); return o
def qfwd(o, X, trace=None):
    """整数のネット。X: (B,T,10)のint8相当。戻り値: 25列分の移動和で出した点数 (B,T',言葉の数)。kws.c と同じ計算"""
    C = o['fc'].shape[0]; rq = lambda v, n: np.clip((np.round(v).astype(np.int64) + o[n + '_b']) * o[n + '_m'] + (1 << 23) >> 24, 0, 127).astype(np.float32); F = {k: v.astype(np.float32) for k, v in o.items() if v.dtype == np.int8}
    y = rq(Net.patch(X.astype(np.float32)) @ F['conv'], 'conv'); tr = [y]
    for l in range(L):
        T = y.shape[1] - 2; w = F[f'dw{l}']; z = np.zeros((y.shape[0], T, FQ, C), np.float32)
        for t in range(3): h = y[:, t:T + t]; z += h * w[t, 1]; z[:, :, 1:] += h[:, :, :-1] * w[t, 0]; z[:, :, :-1] += h[:, :, 1:] * w[t, 2]
        y = rq(z, f'dw{l}'); y = rq(y @ F[f'pw{l}'], f'pw{l}'); tr.append(y)
    if trace is not None: trace += tr
    e = np.concatenate([np.zeros((y.shape[0], 1, C)), np.cumsum(y.sum(2, dtype=np.float64), 1)], 1); e = e[:, 25:] - e[:, :-25]; return (e @ o['fc'].astype(np.float64)).astype(np.int64) + o['fcb']
def norm(X, N): return np.clip(((X - N[0]) * N[1] + (1 << 15)) >> 16, -127, 127)
def train(X, Y, NC, C, epochs, seed, show=print):
    """X: (件数,74,10)の特徴量、Y: 言葉の番号。戻り値: 整数にした重み"""
    g = np.random.default_rng(seed); t0 = time.time(); K = NC - 2
    mu, sd = X.reshape(-1, 10).mean(0), X.reshape(-1, 10).std(0); N = np.stack([np.round(mu), np.round(32 / sd * 65536)]).astype(np.int64)
    Xn = norm(X, N).astype(np.float32) / 32; net = Net(C, NC, g); B = 64; n = 0; tot = epochs * (len(Y) // B); W = np.ones(NC); W[K] = .7
    for ep in range(epochs):
        o = g.permutation(len(Y)); ls = 0.
        for j in range(len(Y) // B):
            i = o[j * B:j * B + B]; x = Xn[i].copy()
            for q in x: a = g.integers(0, 70); q[a:a + g.integers(0, 7)] = 0; q[:, g.integers(1, 10)] *= g.random() > .3; q[:, 0] += g.uniform(-.7, .7)       # 一部を隠して、丸暗記を防ぐ
            z, c = net.fwd(x, True); p = softmax(z); y = np.eye(NC, dtype=np.float32)[Y[i]] * .95 + .05 / NC; w = W[Y[i]][:, None]
            ls -= (y * np.log(p + 1e-9)).sum(1).mean(); n += 1; net.step(net.back(c, ((p - y) * w / B).astype(np.float32)), 3e-3 * .5 * (1 + np.cos(np.pi * n / tot)) + 1e-5)
        show(f'学習 {ep + 1}/{epochs}周 損失{ls / (len(Y) // B):.3f} {time.time() - t0:.0f}秒', flush=True)
    return dict(N=N, **quant(net, Xn[g.permutation(len(Y))[:600]]))
def probs(o, X):
    """特徴量の列から、3回平均した確率を出す。app.c の softmax と同じ"""
    p = softmax(qfwd(o, norm(X, o['N'])[None])[0] * o['scale']); return (p[2:] + p[1:-1] + p[:-2]) / 3
def judge(p, group, wake=.5, cmd=.6, confirm=5, listen=5.):
    """聞き取りの判定。app.c の decide と同じ。戻り値: [(時刻(標本の番号), 'W'=起動 か キーの番号)]。confirmは、しきい値を超えてから決めるまでに待つ回数(1回40ms)"""
    g = np.stack([p[:, k].sum(1) for k in group], 1); ev = []; i = 0; n = len(p); t = lambda i: (i + 2) * 640 + 24000
    while i < n:
        if p[i, 0] <= wake: i += 1; continue
        ev.append((t(i), 'W')); end = i + int(listen * 25); i += 8
        while i < min(n, end):
            if g[i].max() > cmd: j = min(n, i + confirm + 1); ev.append((t(j - 1), int(g[i:j].mean(0).argmax()))); i = j + 15; break
            i += 1
    return ev
