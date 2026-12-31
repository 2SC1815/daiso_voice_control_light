// jlisp: Jieli BR25系のライトに給電し、ISPで書き込みモードへ移す  Raspberry Pi Pico (RP2040)
//
//   GP26 (31番) --[100Ω]-- ライトの USB D+ （PCのUSB D+ にもつなぐ）
//   GP27 (32番) --[100Ω]-- ライトの USB D- （PCのUSB D- にもつなぐ）
//   GP16〜GP19 (21,22,24,25番) -- 4本ともライトの5V入力パッド（3.3Vで給電する）
//   GP28 (34番) -- ライトの5V入力パッド（電圧の測定）
//   GND  (38番) -- ライトのGND（PCのUSBのGNDとも共通）
//   PCのUSBの5Vは、ライトにつながないこと。Picoが壊れる。
//
// 人が画面で操作するものではない。PCの tools/light.py が、USBのシリアルで1行ずつ命令を送る。
//   命令  ? / id / enter / volt / on / off / release
//   返事  途中経過は「# 」、最後は必ず「OK 名前=値 ...」か「ERR 種類 名前=値 ...」の1行
// フラッシュを読み書きする機能はない。それはPCが、ライトのUSBを通して直接行う。
// 参考: https://github.com/kagaimiq/jielie/blob/main/isp/isp/isp.md
#include <stdio.h>
#include <string.h>
#include "pico/stdlib.h"
#include "hardware/adc.h"
#include "hardware/clocks.h"
#include "isp_dfu.h"               // tools/bin2h.py で firmware/isp_dfu から作る

#define VERSION   "1.1"
#define PIN_DP    26                          // ADC0
#define PIN_DM    27                          // ADC1
#define PIN_RAIL  28                          // ADC2
#define PWR_FIRST 16
#define PWR_COUNT 4
#define PWR_MASK  (0xFu << PWR_FIRST)
#define KEY_HALF_NS   4000                    // 鍵とチップIDを送る速さ（クロックの半周期）
#define LOAD_HALF_NS  1000                    // プログラムを送る速さ
#define HIGH_MV       2000
#define EXT_MV        2000                    // 給電していないのにこれを超えたら、外から来ている
#define TRIES         10
#define CHIP_BR25     0x5F
#define DIRECT_US     3000                    // 給電から鍵までの待ち。BR25が鍵を受け付けたのは約2〜10ms（実測）
// IDを読み返す間に、チップがクロックを1つ余分に数えると、0x5F(1011111)の0が抜けて、こう読める。入口は開いている
#define SLIPPED(id)   ((id) == 0x7E || (id) == 0x7F)

static uint32_t half, last_id;
static bool powered;

// ---- 電圧、信号線、電源 -------------------------------------------------------
static uint32_t read_mv(uint ch) {
    adc_select_input(ch);
    return adc_read() * 3300u / 4095u;
}

static void lines_release(void) {
    for (uint p = PIN_DP; p <= PIN_DM; p++) {
        gpio_set_dir(p, GPIO_IN);
        gpio_disable_pulls(p);
    }
}

static void lines_drive(void) {
    for (uint p = PIN_DP; p <= PIN_DM; p++) {
        gpio_put(p, 0);
        gpio_set_dir(p, GPIO_OUT);
    }
}

static void power_release(void) { gpio_set_dir_in_masked(PWR_MASK); powered = false; }

// 給電の端子を駆動する前に必ず呼ぶ。外から電圧が来ていれば、その値(mV)を返し、何も駆動しない
static uint32_t external_mv(void) {
    power_release();
    lines_release();
    gpio_set_pulls(PIN_RAIL, false, true);
    uint32_t mv = 0;
    for (int i = 0; i < 30; i++) {            // 自分が残した電荷なら、すぐ抜ける
        sleep_ms(10);
        if ((mv = read_mv(2)) < EXT_MV) break;
    }
    gpio_disable_pulls(PIN_RAIL);
    return mv < EXT_MV ? 0 : mv;
}

static void power_off(void) {                 // Lowに引いて、残った電荷も抜く
    lines_release();
    gpio_put_masked(PWR_MASK, 0);
    gpio_set_dir_out_masked(PWR_MASK);
    sleep_ms(400);
    powered = false;
}

static bool power_on(void) {                  // 1本で充電を始め、2Vを超えたら4本にする
    gpio_set_dir_in_masked(PWR_MASK);
    gpio_put_masked(PWR_MASK, PWR_MASK);
    uint32_t t0 = time_us_32();
    gpio_set_dir(PWR_FIRST, GPIO_OUT);
    while (read_mv(2) < 2000)
        if (time_us_32() - t0 > 50000) { power_off(); return false; }
    gpio_set_dir_out_masked(PWR_MASK);
    return powered = true;
}

// ---- ISP: D+がクロック、D-がデータ。MSBから送り、チップは立ち下がりで読む ----------------
static void speed(uint32_t ns) { half = (uint64_t)clock_get_hz(clk_sys) * ns / 1000000000u; }

static void clock_bit(void) {
    busy_wait_at_least_cycles(half);
    gpio_put(PIN_DP, 1);
    busy_wait_at_least_cycles(half);
    gpio_put(PIN_DP, 0);
}

static void send(uint32_t v, int bits) {
    for (int i = bits - 1; i >= 0; i--) {
        // クロックが下がりきるまで、前のビットを保つ。すぐ変えると、抵抗や配線で信号がなまったときに次のビットを読まれる
        busy_wait_at_least_cycles(half / 2);
        gpio_put(PIN_DM, (v >> i) & 1);
        clock_bit();
    }
}

static int read_bits = 32;
static uint32_t read_buffer(void) {           // 命令5 + 空き3 + データ32
    send(0x07, 5);
    gpio_set_pulls(PIN_DM, false, true);      // 応答がなければ0と読めるように
    gpio_set_dir(PIN_DM, GPIO_IN);
    for (int i = 0; i < 3; i++) clock_bit();
    uint32_t v = 0;
    for (int i = 0; i < read_bits; i++) {
        busy_wait_at_least_cycles(half);
        gpio_put(PIN_DP, 1);                  // 立ち上がりでチップが更新
        busy_wait_at_least_cycles(half);
        v = (v << 1) | gpio_get(PIN_DM);
        gpio_put(PIN_DP, 0);
    }
    gpio_put(PIN_DM, 0);
    gpio_set_dir(PIN_DM, GPIO_OUT);
    return v;
}

static uint32_t chip_id(void) {
    send(0x1F, 5);
    send(0, 11);
    return read_buffer();
}

static void key(void) {
    lines_drive();
    send(0xFF, 8);
    send(0x01F9A8, 24);
    send(0x00000000, 32);
    send(0x00A80000, 32);
}

typedef enum { E_OK, E_POWER, E_ENTRY } enter_t;

// 電源を入れ直し、入口の鍵を送る。鍵が届く時期を少しずつ変えて、最大6回入れ直す
static enter_t isp_enter(void) {
    static const uint32_t delay_us[] = {0, 100, 300, 1000, 3000, 10000};
    last_id = 0;
    for (uint k = 0; k < count_of(delay_us); k++) {
        power_off();
        if (!power_on()) return E_POWER;
        busy_wait_us_32(delay_us[k]);
        speed(KEY_HALF_NS);
        uint32_t t0 = time_us_32();
        while (time_us_32() - t0 < 100000) {
            key();
            uint32_t id = chip_id();
            if (id) last_id = id;
            if (id == CHIP_BR25 && chip_id() == id) return E_OK;      // 2回続けて同じ値なら本物とみなす
        }
    }
    return E_ENTRY;
}

static void isp_load(const uint32_t *p, uint32_t words) {             // 0x10000のRAMへ送って動かし、線を離す
    speed(LOAD_HALF_NS);
    for (uint32_t i = 0; i < words; i++) {
        send(0x18, 5);                        // RAMへ1語
        send(p[i], 32);
        send(0, 3);
        send(0x12, 5);                        // 次の番地へ
        send(0, 11);
    }
    send(0x19, 5);                            // CPUを動かす
    send(0, 11);
    gpio_put(PIN_DM, 0);
    for (int i = 0; i < 500; i++) clock_bit();                        // テストモードを抜けるまでのクロック
    lines_release();
    gpio_set_pulls(PIN_DP, false, true);
    gpio_set_pulls(PIN_DM, false, true);
}

// D+が続けて50msの間Highになるまで待つ。送ったプログラムは、自分のCRCが合うときだけD+を上げる
static uint32_t wait_dp_high(uint32_t limit_ms) {
    uint32_t t0 = time_us_32(), since = t0, t;
    while ((t = time_us_32()) - t0 < limit_ms * 1000) {
        if (read_mv(0) < HIGH_MV) since = t;
        if (t - since >= 50000) return (since - t0) / 1000 + 1;
    }
    return 0;
}

// IDを読まずに、鍵を1回だけ送ってすぐプログラムを送る。読み返さないので、クロックのずれが起きない。
// 届いたかどうかは、プログラム自身のCRC検査とD+で分かる。戻り値: D+が上がるまでのms。0は失敗
static uint32_t isp_direct(void) {
    power_off();
    if (!power_on()) return 0;
    lines_drive();
    busy_wait_us_32(DIRECT_US);
    speed(KEY_HALF_NS);
    key();
    isp_load(isp_dfu, count_of(isp_dfu));
    return wait_dp_high(200);
}

// ---- 命令 --------------------------------------------------------------------
static bool blocked(void) {
    uint32_t mv = external_mv();
    if (mv) printf("ERR EXTPOWER rail=%lu\n", (unsigned long)mv);
    return mv != 0;
}

static void err_enter(enter_t e) {
    uint32_t mv = read_mv(2);
    power_off();
    printf(e == E_POWER ? "ERR NOPOWER rail=%lu\n" : "ERR ENTRY rail=%lu last=%02lX\n", (unsigned long)mv, (unsigned long)last_id);
}

static void cmd_id(void) {
    if (blocked()) return;
    enter_t e = E_ENTRY;
    int k = 1;
    for (; k <= 3 && (e = isp_enter()) == E_ENTRY && !SLIPPED(last_id); k++) printf("# 入口が開かないので、やり直します（%d回目、last=%02lX）\n", k, (unsigned long)last_id);
    if (e == E_ENTRY && SLIPPED(last_id)) printf("# IDの読み返しが1ビットずれています（%02lX）。D+、D-、GNDの接触と、線の長さを確かめてください\n", (unsigned long)last_id);
    else if (e != E_OK) { err_enter(e); return; }
    uint32_t mv = read_mv(2);
    power_off();
    printf("OK id=%02X tries=%d rail=%lu\n", CHIP_BR25, k, (unsigned long)mv);
}

static void cmd_enter(void) {
    if (blocked()) return;
    enter_t e = E_ENTRY;
    for (int k = 1; k <= TRIES; k++) {
        if (getchar_timeout_us(0) == 3) { power_off(); printf("ERR CANCEL\n"); return; }        // Ctrl+C
        e = isp_enter();
        if (e == E_POWER) break;              // 短絡の恐れがあるので繰り返さない
        if (e == E_ENTRY && SLIPPED(last_id)) {
            printf("# IDの読み返しが1ビットずれています（%02lX）。IDを読まずに送ります（%d回目）\n", (unsigned long)last_id, k);
            uint32_t up = isp_direct(), mv = read_mv(2);
            if (up) { lines_release(); printf("OK id=%02X tries=%d up=%lu rail=%lu direct=1\n", CHIP_BR25, k, (unsigned long)up, (unsigned long)mv); return; }
            continue;
        }
        if (e == E_ENTRY) { printf("# 入口が開かないので、やり直します（%d回目、last=%02lX）\n", k, (unsigned long)last_id); continue; }
        isp_load(isp_dfu, count_of(isp_dfu));
        uint32_t up = wait_dp_high(200), mv = read_mv(2);
        if (up) {
            lines_release();                  // 給電は続ける
            printf("OK id=%02X tries=%d up=%lu rail=%lu\n", CHIP_BR25, k, (unsigned long)up, (unsigned long)mv);
            return;
        }
        printf("# 送信が欠けたので、やり直します（%d回目）\n", k);
    }
    if (e == E_OK) { uint32_t mv = read_mv(2); power_off(); printf("ERR LOAD rail=%lu\n", (unsigned long)mv); }
    else err_enter(e);
}

// 調査用: probe 待ち時間us 鍵の回数 鍵の半周期ns IDの半周期ns 鍵の後の待ちus  → IDを4回読む
static void cmd_probe(const char *s) {
    unsigned d, n, h, r, g; int x = 0, y = 0;     // x: 鍵の直後、y: IDを1回読むたびに、足す(負なら減らす)クロックの数
    if (blocked()) return;
    if (sscanf(s, "%u %u %u %u %u %d %d", &d, &n, &h, &r, &g, &x, &y) < 5) { printf("ERR COMMAND\n"); return; }
    power_off();
    if (!power_on()) { err_enter(E_POWER); return; }
    lines_drive();
    busy_wait_us_32(d);
    speed(h);
    for (unsigned i = 0; i + 1 < n; i++) key();
    send(0xFF, 8); send(0x01F9A8, 24); send(0, 32);
    send(0x00A80000u >> (x < 0 ? -x : 0), 32 - (x < 0 ? -x : 0));
    for (int i = 0; i < x; i++) send(0, 1);
    busy_wait_us_32(g);
    speed(r);
    uint32_t v[4];
    for (int i = 0; i < 4; i++) {
        send(0x1F, 5);
        send(0, 11);
        read_bits = 32 + (y < 0 ? y : 0);
        v[i] = read_buffer();
        read_bits = 32;
        for (int j = 0; j < y; j++) send(0, 1);
    }
    power_off();
    printf("OK a=%lX b=%lX c=%lX d=%lX\n", (unsigned long)v[0], (unsigned long)v[1], (unsigned long)v[2], (unsigned long)v[3]);
}

// 調査用: 給電した後、線を駆動せずに、D+とD-の変化した時刻を200ms分記録する
static void cmd_edges(void) {
    static uint32_t t[60]; static uint8_t l[60];
    if (blocked()) return;
    power_off();
    gpio_set_pulls(PIN_DP, false, true); gpio_set_pulls(PIN_DM, false, true);
    if (!power_on()) { err_enter(E_POWER); return; }
    uint32_t t0 = time_us_32(), last = 9, n = 0, e = 0;
    while (time_us_32() - t0 < 200000) {
        uint32_t x = gpio_get(PIN_DP) << 1 | gpio_get(PIN_DM);
        if (x != last) { if (n < count_of(t)) { t[n] = time_us_32() - t0; l[n++] = x; } last = x; e++; }
    }
    for (uint32_t i = 0; i < n; i++) printf("# %lu us D+=%d D-=%d\n", (unsigned long)t[i], l[i] >> 1, l[i] & 1);
    power_off();
    printf("OK edges=%lu\n", (unsigned long)e);
}

static void cmd_direct(void) {                // 調査用: IDを読まない送信を1回だけ試す
    if (blocked()) return;
    uint32_t up = isp_direct(), mv = read_mv(2);
    lines_release();
    printf("OK up=%lu rail=%lu\n", (unsigned long)up, (unsigned long)mv);
}

static void cmd_on(void) {                    // 普段の起動
    if (blocked()) return;
    power_off();
    if (!power_on()) { err_enter(E_POWER); return; }
    sleep_ms(20);
    printf("OK rail=%lu\n", (unsigned long)read_mv(2));
}

static void run(const char *s) {
    if (!strcmp(s, "?")) printf("OK jlisp=" VERSION " payload=%u crc=%04lX\n", (unsigned)sizeof isp_dfu, (unsigned long)(isp_dfu[count_of(isp_dfu) - 1] & 0xFFFF));
    else if (!strcmp(s, "id")) cmd_id();
    else if (!strcmp(s, "enter")) cmd_enter();
    else if (!strcmp(s, "edges")) cmd_edges();
    else if (!strncmp(s, "probe ", 6)) cmd_probe(s + 6);
    else if (!strcmp(s, "direct")) cmd_direct();
    else if (!strcmp(s, "volt")) printf("OK rail=%lu dp=%lu dm=%lu powered=%d\n", (unsigned long)read_mv(2), (unsigned long)read_mv(0), (unsigned long)read_mv(1), powered);
    else if (!strcmp(s, "on")) cmd_on();
    else if (!strcmp(s, "off")) { if (!blocked()) { power_off(); printf("OK\n"); } }
    else if (!strcmp(s, "release")) { power_release(); lines_release(); printf("OK\n"); }
    else printf("ERR COMMAND\n");
}

int main(void) {
    adc_init();
    adc_gpio_init(PIN_RAIL);
    gpio_init_mask(PWR_MASK | (1u << PIN_DP) | (1u << PIN_DM));       // すべて入力。電圧を調べるまでは何も駆動しない
    for (uint p = PWR_FIRST; p < PWR_FIRST + PWR_COUNT; p++) {
        gpio_disable_pulls(p);
        gpio_set_drive_strength(p, GPIO_DRIVE_STRENGTH_12MA);
    }
    for (uint p = PIN_DP; p <= PIN_DM; p++) {
        gpio_disable_pulls(p);
        // 強く駆動する。弱い(2mA)と、ライトがD-で返事をする間にD+がノイズを受け、クロックを余分に数えられてIDがずれた
        // PCの信号とぶつかったときの電流は、外付けの抵抗が抑える（概算で、560Ωなら約6mA、100Ωなら約23mA。PC側の抵抗を45Ω、Pico側を0Ωと仮定した。未測定）
        gpio_set_drive_strength(p, GPIO_DRIVE_STRENGTH_12MA);
        gpio_set_slew_rate(p, GPIO_SLEW_RATE_FAST);
    }
    stdio_init_all();
    char line[64];
    uint n = 0;
    for (;;) {
        int c = getchar_timeout_us(100000);
        if (c < 0) continue;
        if (c == '\r' || c == '\n') {
            line[n < sizeof line ? n : 0] = 0;                        // 長すぎる行は捨てる
            if (n) run(line);
            n = 0;
        } else if (n < sizeof line) line[n++] = c;
    }
}
