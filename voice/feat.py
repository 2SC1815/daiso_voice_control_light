"""音から特徴量を作る。firmware/user_voicekey/kws.c と同じ整数の計算を、numpyでまとめて行う"""
import numpy as np
HOP, WIN = 320, 512
q15 = lambda x: np.clip(np.round(np.asarray(x) * 32767), -32768, 32767).astype(np.int64)
WINT = q15(.54 - .46 * np.cos(np.pi * np.arange(256) / 256)); TW = q15(np.sin(2 * np.pi * np.arange(512) / 512))
_m = lambda f: 2595 * np.log10(1 + f / 700)
_x = np.clip((_m(np.arange(257) * 31.25) - _m(20)) / (_m(7600) - _m(20)) * 39, 0, 38.99); MEL_OF = _x.astype(np.int64); MEL_W = ((_x % 1) * 32767).astype(np.int64)
DCT = q15(np.cos(np.pi * np.arange(10)[:, None] * (np.arange(40) + .5) / 40))
REV = np.array([int(f'{i:09b}'[::-1], 2) for i in range(512)])
def lg2(v):
    v = np.maximum(v, 1); e = np.floor(np.log2(v.astype(np.float64))).astype(np.int64); return (e << 8) + (((v << (31 - e)) >> 23) & 255)
def mfcc(x):
    """x: int16の音。戻り値: (枠の数, 10)"""
    n = (len(x) - WIN) // HOP + 1; f = np.lib.stride_tricks.sliding_window_view(x.astype(np.int64), WIN)[::HOP][:n]
    pk = np.maximum(np.abs(f).max(1), 1); s = np.clip(13 - np.floor(np.log2(pk)).astype(np.int64), 0, 13)
    f = (f << s[:, None]) * np.concatenate([WINT, WINT[::-1]]) >> 15; re = np.zeros_like(f); re[:, REV] = f; im = np.zeros_like(re); m = 1
    while m < 512:
        k = np.arange(m) * (256 // m); c, w = TW[(k + 128) & 511], -TW[k]; R, I = re.reshape(n, -1, 2, m), im.reshape(n, -1, 2, m); b, d = R[:, :, 1], I[:, :, 1]
        xr, xi = (b * c - d * w) >> 15, (b * w + d * c) >> 15; ur, ui = R[:, :, 0].copy(), I[:, :, 0].copy()
        R[:, :, 0], I[:, :, 0], R[:, :, 1], I[:, :, 1] = (ur + xr) >> 1, (ui + xi) >> 1, (ur - xr) >> 1, (ui - xi) >> 1; m *= 2
    p = re[:, 1:256] ** 2 + im[:, 1:256] ** 2; hi = (p >> 8) * MEL_W[1:256] >> 7; mel = np.zeros((41, n), np.int64)
    np.add.at(mel, MEL_OF[1:256], (p - hi).T); np.add.at(mel, MEL_OF[1:256] + 1, hi.T); mel = lg2(mel[:40].T + 1) - (s[:, None] << 9)
    return (mel[:, None, :] * DCT >> 4).sum(2) >> 11
