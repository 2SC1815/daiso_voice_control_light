/* 音声で操作するメディアキー: 認識、判定、LED、メディアキーの送信、COMポートに出す文。1msごとに user_voicekey.s から app() が呼ばれる。

   COMポートに出る文(英数字だけ。時刻は、認識を始めてからの秒)
     [  12.34] * COMPUTER 87% (listening)          ウェイクワードを聞き取った。LEDが点灯する
     [  13.90] * saisei 92% -> PLAY/PAUSE          コマンドを聞き取った。LEDが0.5秒点滅して消える。%は同じ動作の言葉の合計
     [  13.95] * key dropped                       PCがキーを受け取らなかったので、残りを捨てた(PCの休止中など)
     [  17.34] * timeout                           5秒間コマンドがなかった。LEDが消える
     [  18.00] peak=1234 wake=3% cmd=5% mae cpu=35% late=0     1秒ごとの様子。peakは音の大きさの最大、wakeとcmdはこの1秒の最大の確率。
                                                   lateは、計算が間に合わず音を落とした疑いのある回数
   PCからの命令。1行に1つ
     I        版を表示する
     D0 D1 D2 出す量。0=聞き取った結果だけ、1=1秒ごとの様子も(最初の設定)、2=40msごとに全部の言葉の確率も(words.txt の順。最後の2つは、その他と無音)
     G8       マイクの増幅の設定。0〜14。学習用の録音と同じ8が基準
     T50 60   ウェイクワードとコマンドのしきい値(%)
     L        LEDの点滅を試す
     Q0 Q1    メディアキーを送らない、送る(最初は送る)
     V5       words.txt で repeat を付けたキー(音量)を、1回の声で押す回数。1〜25。Windowsでは1回で2%変わる
     P0〜P4   声を使わずにキーを送る。0=再生/一時停止、1=次の曲、2=前の曲、3=音量を上げる、4=下げる(words.txt の key の順。repeat は後ろ)。Q0でも送る
     K        決まった音で計算し、結果の検算値と、1回の計算にかかった時間(マイクロ秒)を返す。検算値をシミュレーターの値と比べると、
              ライトの上で計算が正しいかがわかる。認識は始めからやり直す
   できないときは NG を返す。

   言葉とキーは voice/words.txt で決める。make.py が、番号と名前を model.h に書き出す。
   判定の手順は voice/net.py の judge と同じ。 */
#include <stddef.h>
void *memset(void *, int, size_t);
void *memcpy(void *restrict, const void *restrict, size_t);
#include "../common_c/light.h"
#include "kws.c"

#define VAR(o) REG(0x13000 + (o))      /* user_voicekey.s と common/ の変数 */
#define V_CFG VAR(32)
#define V_RPTR VAR(0x108)
#define V_RLEN VAR(0x10C)
#define V_DTR VAR(0x110)
#define ADC_CON REG(0x1E2F40)
#define ADC_SRP REG(0x1E2F54)
#define ADC_SRN REG(0x1E2F58)
#define ADA_CON1 REG(0x1E19E4)
#define NOW REG(0x1E0604)              /* 48MHzで数え続けるタイマー */
#define ADC_BUF ((const int16_t *)0x14000)
#define N 320

#define MS 48000u
#ifdef KWS_FAKE                        /* 試験用: 計算の代わりに、用意した点数を使い、計算にかかる時間だけ待つ(simtest.py) */
static void spin(uint32_t n) { uint32_t t = NOW; while (NOW - t < n) ; }
#define feature() spin(KWS_FAKE * 167)
#define net_step() (spin(KWS_FAKE * 326), memcpy(score, (const void *)(0x28000 + sizeof score * steps), sizeof score))
#define COPY 8
#else
#define COPY N
#endif
#define FIRST 35                       /* 直近1秒分がそろい、3回の平均が取れるまでの回数 */
#define LISTEN 125                     /* コマンドを待つ回数。40ms×125=5秒 */
#define CONFIRM 6                      /* しきい値を超えてから、平均して決める回数 */
static const char *const WORD[NC] = {WORD_NAMES, "(other)", "(silence)"};
static const char *const ACT[GROUPS] = {KEY_NAMES};
static const uint8_t GROUP[WORDS] = {WORD_KEYS};      /* 言葉の番号 → キーの番号。0番はウェイクワードなので使わない */

/* ---- COMポートへ出す文。輪になった領域にためて、60バイトずつUSBの処理へ渡す ---- */
#define TXN 2048u
static char tx[TXN], line[200]; static uint32_t txw, txr, ln;
static void ch(char c) { if (ln < sizeof line) line[ln++] = c; }
static void str(const char *s) { while (*s) ch(*s++); }
static void num(uint32_t v, int width) { char b[10]; int n = 0; do b[n++] = '0' + v % 10; while (v /= 10); while (width-- > n) ch(' '); while (n) ch(b[--n]); }
static void end(void) {                /* 1行を送る。PCが開いていないか、空きがなければ捨てる */
    str("\r\n");
    if (V_DTR && txw - txr + ln + 64 <= TXN) for (uint32_t i = 0; i < ln; i++) tx[txw++ % TXN] = line[i];
    ln = 0;
}
static void pump(void) {
    uint32_t n = txw - txr, o = txr % TXN;
    if (!n || V_RLEN) return;
    if (n > 60) n = 60;                /* 64ちょうどで終わると、PCが続きを待つ */
    if (n > TXN - o) n = TXN - o;
    V_RPTR = (uint32_t)&tx[o]; V_RLEN = n; txr += n;
}

/* ---- メディアキー。端点3で、押しているキーを1バイトで送る ---- */
#define V_KEYRST VAR(0x114)
#define KEY_GAP (20 * MS)              /* 押す、離す、次に押す、の間隔 */
#define KEY_LIMIT (300 * MS)           /* PCがこの時間受け取らなければ、あきらめる */
static uint32_t key_t; static uint8_t key_off, key_bit, key_left, key_down, key_drop, volume;
static uint32_t musb(uint32_t v) {     /* USBコアのレジスタの読み書き。common/usb.inc の musb_read、musb_write と同じ */
    REG(0x1E1804) = v; __asm__ volatile("csync");
    for (int n = 0; n < 10000; n++) { v = REG(0x1E1804); if (v & 0x8000) return v & 0xFF; }
    return 0;
}
#define MUSB_READ(r) musb(((r) | 0x40) << 8)
#define MUSB_WRITE(r, v) musb((r) << 8 | (v))
static void key_put(uint32_t v) {
    REG(0x13200) = v; __asm__ volatile("csync");
    REG(0x1E1814) = 1; MUSB_WRITE(0x11, 1); key_t = NOW;      /* 長さを書くとUSBの回路へ写る。次に、送ってよいと伝える */
}
static void key_press(int a) { key_bit = 1 << a; key_left = a >= FIRST_REPEAT ? volume : 1; }
static void key_task(void) {
    if (V_KEYRST) { V_KEYRST = 0; key_left = 0; key_down = 1; }      /* 送信待ちが消えた。念のため「離した」を送る */
    if (!key_left && !key_down) return;
    MUSB_WRITE(14, 3);
    if (!(MUSB_READ(0x11) & 1)) {                                    /* 前の分をPCが受け取った */
        if (NOW - key_t >= KEY_GAP) {
            if (key_down) { key_down = 0; key_put(0); }
            else { key_left--; key_down = 1; key_put(key_bit); }
        }
    } else if (NOW - key_t >= KEY_LIMIT) {                           /* 受け取らない。後から押されないように捨てる */
        if (key_down) { MUSB_WRITE(0x11, 8); key_down = 0; key_put(0); }
        key_left = 0; key_drop = 1;
    }
    MUSB_WRITE(14, 0);
}

/* ---- LED ---- */
static uint32_t blink_t; static uint8_t blinking;
static void blink(void) { blinking = 1; blink_t = NOW; led_off(); }
static void led_task(void) {           /* 0.1秒の周期で5回 */
    if (!blinking) return;
    uint32_t k = (NOW - blink_t) / (50 * MS);
    if (k >= 10) blinking = 0;
    if (k < 10 && (k & 1)) led_on(); else led_off();
}

/* ---- 判定 ---- */
static uint32_t frames, steps, next, until; static uint16_t ph[3][NC]; static uint32_t acc[GROUPS], accw[WORDS]; static int p[NC], th_w, th_c; static uint8_t state, count, level, opened;
static uint32_t wake_max, cmd_max, cmd_word, peak, busy, late, last_in;
static void stamp(void) { uint32_t c = frames * 2; ch('['); num(c / 100, 4); ch('.'); ch('0' + c / 10 % 10); ch('0' + c % 10); str("] "); }
static int pct(uint32_t q) { return (q * 100 + 16384) >> 15; }
static void softmax(void) {            /* score から、3回平均した確率 p(32768が100%)を出す */
    int32_t x[NC], mx = INT32_MIN; uint32_t e[NC], s = 0;
    for (int k = 0; k < NC; k++) { x[k] = (int64_t)score[k] * score_mul >> 24; if (x[k] > mx) mx = x[k]; }      /* 256が1.0 */
    for (int k = 0; k < NC; k++) { uint32_t d = (uint32_t)(mx - x[k]) >> 2; e[k] = d < 640 ? exp_tab[d] : 0; s += e[k]; }
    for (int k = 0; k < NC; k++) ph[steps % 3][k] = (e[k] << 15) / s;
    for (int k = 0; k < NC; k++) p[k] = (ph[0][k] + ph[1][k] + ph[2][k]) / 3;
}
static void decide(void) {
    enum { IDLE, WAIT, SURE }; uint32_t g[GROUPS] = {0}, top = 0; int w = 1;
    for (int k = 1; k < WORDS; k++) { g[GROUP[k]] += p[k]; if (p[k] > p[w]) w = k; }
    for (int i = 0; i < GROUPS; i++) if (g[i] > top) top = g[i];
    if ((uint32_t)p[0] > wake_max) wake_max = p[0];
    if (top > cmd_max) { cmd_max = top; cmd_word = w; }
    if (state == WAIT && steps >= until) { state = IDLE; led_off(); stamp(); str("* timeout"); end(); }
    if (state == IDLE && steps >= next && p[0] > th_w) { state = WAIT; next = steps + 8; until = steps + LISTEN; blinking = 0; led_on(); stamp(); str("* " WAKE_NAME " "); num(pct(p[0]), 0); str("% (listening)"); end(); return; }
    if (state == WAIT && steps >= next && (int)top > th_c) { state = SURE; count = 0; for (int i = 0; i < GROUPS; i++) acc[i] = 0; for (int k = 1; k < WORDS; k++) accw[k] = 0; }
    if (state != SURE) return;
    for (int i = 0; i < GROUPS; i++) acc[i] += g[i];
    for (int k = 1; k < WORDS; k++) accw[k] += p[k];
    if (++count < CONFIRM) return;
    int a = 0; for (int i = 1; i < GROUPS; i++) if (acc[i] > acc[a]) a = i;
    w = 0; for (int k = 1; k < WORDS; k++) if (GROUP[k] == a && (!w || accw[k] > accw[w])) w = k;
    state = IDLE; next = steps + 16; blink(); stamp(); str("* "); str(WORD[w]); ch(' '); num(pct(acc[a] / CONFIRM), 0); str("% -> "); str(ACT[a]); end(); if (!key_off) key_press(a);
}
static void restart(void) { memset(feat, 0, sizeof feat); memset(hist, 0, sizeof hist); memset(ring, 0, sizeof ring); memset(sum, 0, sizeof sum); memset(ph, 0, sizeof ph); pos = 0; frames = steps = next = 0; state = 0; busy = late = wake_max = cmd_max = peak = 0; cmd_word = 1; last_in = 0; blinking = 0; led_off(); }

static void listen(const int16_t *in) {      /* 20ms分の音が届いた */
#ifndef KWS_FAKE
    for (int i = 0; i < 512 - N; i++) pcm[i] = pcm[i + N];
#endif
    for (int i = 0; i < COPY; i++) { int v = in[i], a = v < 0 ? -v : v; pcm[512 - N + i] = v; if ((uint32_t)a > peak) peak = a; }
    ADC_SRN = N; ADC_CON |= 0x40;            /* 写し終えたことを、計算の前に伝える */
    uint32_t t = NOW; if (last_in && t - last_in > 39 * MS) late++;
    last_in = t ? t : 1;
    feature(); frames++;
    if (frames >= 10 && !(frames & 1)) {
        net_step(); softmax();
        if (++steps >= FIRST) decide();
        if (level == 2) { stamp(); str("p"); for (int k = 0; k < NC; k++) { ch(' '); num(pct(p[k]), 0); } end(); }
    }
    busy += NOW - t;
    if (frames % 50 == 0) {
        if (level) { stamp(); str("peak="); num(peak, 0); str(" wake="); num(pct(wake_max), 0); str("% cmd="); num(pct(cmd_max), 0); str("% "); str(WORD[cmd_word]); str(" cpu="); num(busy / (480 * 1000), 0); str("% late="); num(late, 0); end(); }
        wake_max = cmd_max = peak = busy = 0;
    }
}

/* ---- PCからの命令 ---- */
static char cmd[24]; static uint8_t cn, ready;
void app_byte(int c) {
    if (c == '\r' || c == '\n') { if (cn) ready = 1; return; }
    if (ready) { ready = 0; cn = 0; }
    if (cn < sizeof cmd) cmd[cn++] = c;
}
static int get(int *i) { int v = -1; while (*i < cn && cmd[*i] == ' ') ++*i; while (*i < cn && cmd[*i] >= '0' && cmd[*i] <= '9' && v < 1000) v = (v < 0 ? 0 : v) * 10 + cmd[(*i)++] - '0'; return v; }
static void info(void) { str("VLKWS 02 width="); num(CH, 0); str(" wake>"); num(pct(th_w), 0); str("% cmd>"); num(pct(th_c), 0); str("% gain="); num(ADA_CON1 & 31, 0); str(" keys="); str(key_off ? "off" : "on"); str(" volume="); num(volume, 0); end(); }
static void selftest(void) {           /* 特徴量2回とネット1回 */
    uint32_t r = 1, h = 2166136261u, a = 0, b, t;
    restart();
    for (int n = 0; n < 2; n++) {
        for (int i = 0; i < 512; i++) { r = r * 1664525 + 1013904223; pcm[i] = (int32_t)r >> (17 + n % 4); }
        t = NOW; feature(); a += NOW - t;
        for (int k = 0; k < 10; k++) h = (h ^ (uint32_t)mfcc[k]) * 16777619;
    }
    t = NOW; net_step(); b = NOW - t; softmax();
    for (int k = 0; k < NC; k++) { h = (h ^ (uint32_t)score[k]) * 16777619; h = (h ^ ph[0][k]) * 16777619; }
    restart();
    str("K "); for (int i = 28; i >= 0; i -= 4) ch("0123456789ABCDEF"[h >> i & 15]); str(" feature="); num(a / 96, 0); str("us net="); num(b / 48, 0); str("us"); end();
}
static void command(void) {
    int i = 1, c = cmd[0] & 0xDF, a = get(&i), b = get(&i), ok = i == cn && cn < sizeof cmd;
    if (ok && c == 'I' && a < 0) { info(); return; }
    if (ok && c == 'K' && a < 0) { selftest(); return; }
    if (ok && c == 'L' && a < 0) blink();
    else if (ok && c == 'D' && a >= 0 && a <= 2 && b < 0) level = a;
    else if (ok && c == 'Q' && (a == 0 || a == 1) && b < 0) key_off = !a;
    else if (ok && c == 'V' && a >= 1 && a <= 25 && b < 0) volume = a;
    else if (ok && c == 'P' && a >= 0 && a < GROUPS && b < 0) key_press(a);
    else if (ok && c == 'G' && a >= 0 && a <= 14 && b < 0) ADA_CON1 = (ADA_CON1 & ~31u) | a;
    else if (ok && c == 'T' && a >= 1 && a <= 99 && b >= 1 && b <= 99) { th_w = a * 32768 / 100; th_c = b * 32768 / 100; }
    else ok = 0;
    str(ok ? "OK" : "NG"); end();
}

void app(void) {
    static uint8_t on, begun;
    if (!begun) { begun = 1; level = 1; volume = 5; th_w = 50 * 32768 / 100; th_c = 60 * 32768 / 100; led_init(); }
    int got = ADC_CON >> 7 & 1;
    if (!V_CFG) {                            /* PCに認識されるまでは、音を捨てる */
        if (got) { ADC_SRN = N; ADC_CON |= 0x40; }
        if (on) { on = 0; restart(); }
        V_DTR = 0; opened = 0; txr = txw; V_RLEN = 0; cn = ready = 0; key_left = key_down = key_drop = 0; return;
    }
    if (!on) { on = 1; restart(); }
    led_task(); key_task();
    if (key_drop) { key_drop = 0; stamp(); str("* key dropped"); end(); }
    if (!V_DTR) { txr = txw; V_RLEN = 0; opened = 0; cn = ready = 0; }
    else if (!opened) { opened = 1; info(); }
    if (ready) { command(); ready = 0; cn = 0; }
    if (got) listen(ADC_BUF + ADC_SRP);
    pump();
}

extern char __bss_start[], __bss_end[];
__attribute__((section(".head"), used)) static const struct { void (*app)(void); void (*byte)(int); char *b, *e; } head = {app, app_byte, __bss_start, __bss_end};
