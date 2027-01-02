/* ライトの部品をC言語から使うための定義 */
#pragma once
#include <stdint.h>

#define REG(addr) (*(volatile uint32_t *)(addr))

/* LED。PB3、PC4、PC5の3本が基板で1本につながっていて、Lowで点灯する。
   出力の値は0のままにして、向きだけを切り替える(出力=点灯、入力=消灯)。1本でもHighを出すと短絡する */
#define PORTB_OUT REG(0x1E5040)
#define PORTB_DIR REG(0x1E5048)   /* 1が入力 */
#define PORTC_OUT REG(0x1E5080)
#define PORTC_DIR REG(0x1E5088)
#define LED_B 0x08u               /* PB3 */
#define LED_C 0x30u               /* PC4、PC5 */

static inline void led_off(void) { PORTB_DIR |= LED_B; PORTC_DIR |= LED_C; }
static inline void led_on(void) { PORTB_DIR &= ~LED_B; PORTC_DIR &= ~LED_C; }
static inline void led_init(void) { led_off(); PORTB_OUT &= ~LED_B; PORTC_OUT &= ~LED_C; }

/* ウォッチドッグに「動いている」と伝える。約4秒以上呼ばないと、リセットされて書き込みモードへ移る */
static inline void wdt_clr(void) { ((void (*)(void))0x117FC4)(); }

/* 2命令のループを n 回(1以上)まわって待つ。コンパイラの設定で長さが変わらないように、アセンブリで書いている */
static inline void wait_loops(uint32_t n) {
    __asm__ volatile("1:\t%0 += -1\n\tif (%0 != 0) goto 1b" : "+r"(n) : : "cc");
}
