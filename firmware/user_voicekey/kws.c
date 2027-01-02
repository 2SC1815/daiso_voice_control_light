/* 学習済みの重みで動く、音声認識の計算。app.c から読み込む。voice/feat.py と voice/net.py の整数の計算と、同じ値になる。
   feature(): 20msごとに、512点の音から10個の特徴量を作る。 net_step(): 40msごとに、NC個(言葉の数+2)の点数を出す */
#include <stdint.h>
#define FQ 5
#define LAYERS 4
#define POOL 25
#include "model.h"                    /* make.py が作る。言葉の数、ネットの幅(CH)、重み、表 */
/* 作業用 */
int8_t feat[10][10], hist[LAYERS][3][FQ][CH], out[FQ][CH], tmp[CH]; int16_t ring[POOL][CH]; int32_t sum[CH], score[NC], pos;
int16_t pcm[512], re[512], im[512]; int32_t mfcc[10];
static inline int8_t rq(int32_t v, int32_t b, int32_t m) { int64_t x = ((int64_t)(v + b) * m + (1 << 23)) >> 24; return x < 0 ? 0 : x > 127 ? 127 : x; }     /* ReLU込み */
static int32_t dot(const int8_t *a, const int8_t *b, int n) {
    int32_t s = 0;
    for (; n >= 8; n -= 8, a += 8, b += 8) s += a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3] + a[4] * b[4] + a[5] * b[5] + a[6] * b[6] + a[7] * b[7];
    return s;
}
void net_step(void) {
    for (int f = 0; f < FQ; f++) for (int c = 0; c < CH; c++) {
        int32_t s = 0;
        for (int t = 0; t < 10; t++) for (int k = 0; k < 4; k++) { int x = 2 * f + k - 1; if (x >= 0 && x < 10) s += feat[t][x] * w_conv[t][k][c]; }
        out[f][c] = rq(s, conv_b[c], conv_m[c]);
    }
    for (int l = 0; l < LAYERS; l++) {
        for (int f = 0; f < FQ; f++) for (int c = 0; c < CH; c++) { hist[l][0][f][c] = hist[l][1][f][c]; hist[l][1][f][c] = hist[l][2][f][c]; hist[l][2][f][c] = out[f][c]; }
        for (int f = 0; f < FQ; f++) {
            for (int c = 0; c < CH; c++) {
                int32_t s = 0;
                for (int t = 0; t < 3; t++) {
                    const int8_t *h = &hist[l][t][f][c]; s += h[0] * w_dw[l][t][1][c];
                    if (f) s += h[-CH] * w_dw[l][t][0][c];
                    if (f < FQ - 1) s += h[CH] * w_dw[l][t][2][c];
                }
                tmp[c] = rq(s, dw_b[l][c], dw_m[l][c]);
            }
            for (int c = 0; c < CH; c++) out[f][c] = rq(dot(tmp, w_pw[l][c], CH), pw_b[l][c], pw_m[l][c]);
        }
    }
    for (int c = 0; c < CH; c++) { int32_t s = 0; for (int f = 0; f < FQ; f++) s += out[f][c]; sum[c] += s - ring[pos][c]; ring[pos][c] = s; }      /* 直近1秒の合計 */
    pos = pos == POOL - 1 ? 0 : pos + 1;
    for (int k = 0; k < NC; k++) { int32_t s = fc_b[k]; for (int c = 0; c < CH; c++) s += sum[c] * w_fc[k][c]; score[k] = s; }
}
static int32_t lg2(uint32_t v) { if (!v) v = 1; int e = 31 - __builtin_clz(v); return (e << 8) + ((v << (31 - e)) >> 23 & 255); }
void feature(void) {
    int pk = 1, sh = 0; for (int i = 0; i < 512; i++) { int a = pcm[i] < 0 ? -pcm[i] : pcm[i]; if (a > pk) pk = a; }
    sh = 13 - (31 - __builtin_clz(pk)); if (sh < 0) sh = 0;                                    /* 小さい音は、桁を上げてから計算する */
    for (int i = 0; i < 512; i++) { int r = 0; for (int b = 0; b < 9; b++) r |= (i >> b & 1) << (8 - b); re[r] = (pcm[i] * (1 << sh) * win[i < 256 ? i : 511 - i]) >> 15; im[r] = 0; }
    for (int n = 256, m = 1; n; n >>= 1, m <<= 1) for (int j = 0; j < m; j++) {
        int32_t c = tw[(j * n + 128) & 511], s = -tw[j * n];
        for (int i = j; i < 512; i += 2 * m) {
            int32_t xr = (re[i + m] * c - im[i + m] * s) >> 15, xi = (re[i + m] * s + im[i + m] * c) >> 15, ur = re[i], ui = im[i];
            re[i] = (ur + xr) >> 1; im[i] = (ui + xi) >> 1; re[i + m] = (ur - xr) >> 1; im[i + m] = (ui - xi) >> 1;
        }
    }
    uint32_t mel[41] = {0}; int32_t lm[40];
    for (int i = 1; i < 256; i++) { uint32_t p = re[i] * re[i] + im[i] * im[i], hi = (p >> 8) * mel_w[i] >> 7; int b = mel_of[i]; mel[b] += p - hi; mel[b + 1] += hi; }
    for (int b = 0; b < 40; b++) lm[b] = lg2(mel[b] + 1) - (sh << 9);
    for (int k = 0; k < 10; k++) { int32_t s = 0; for (int b = 0; b < 40; b++) s += lm[b] * dct[k][b] >> 4; mfcc[k] = s >> 11; }
    for (int t = 0; t < 9; t++) for (int k = 0; k < 10; k++) feat[t][k] = feat[t + 1][k];
    for (int k = 0; k < 10; k++) { int32_t v = (int32_t)(((int64_t)(mfcc[k] - norm_mean[k]) * norm_mul[k] + (1 << 15)) >> 16); feat[9][k] = v < -127 ? -127 : v > 127 ? 127 : v; }
}
