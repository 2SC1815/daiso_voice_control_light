/* 各プログラムで共用する番地と変数。GPIOの番地は入れない(使う側で定義する) */
	.equ CLOCK,  0x1E0000     /* +0 PWR +8 SYS_DIV +0xC CLK_CON0 +0x10 CON1 +0x14 CON2 +0x40 PLL_CON +0x44 PLL_CON1 +0x58 PLL_CON2 */
	.equ TIMER0, 0x1E0400     /* +0 CON +4 CNT +8 PRD。内蔵RC(約20MHz)で待ち時間に使う */
	.equ TIMER1, 0x1E0500     /* LSBクロック(48MHz)で1msを作る */
	.equ USB,    0x1E1800     /* +0 CON0 +4 CON1 +8 EP0_CNT +0x1C EP0_ADR +0x20 EP1_TADR */
	.equ WLA,    0x1E191C     /* 水晶発振回路 */
	.equ USB_IO, 0x1E5100
	.equ IRQ_EN1, 0x10F104    /* 割り込み8〜15の許可。4ビットずつ */
	.equ ROM_IRQ_NEST, 0x31C84 /* ROMの割り込み禁止の入れ子数。1にしておくとROMの関数がstiしない */

	.equ ROM_WDT_CLR,  0x117FC4
	.equ ROM_SET_BOOT, 0x117FC8
	.equ ROM_P33_OR,   0x117D54
	.equ ROM_P33_TX,   0x117D58

	/* RAMの使い方: 0x12000 本体, 0x13000 変数, 0x13040 EP0, 0x13080 EP1, 0x130C0 状態レポート, 0x13800 スタックの上端 */
	.equ VARS,   0x13000
	.equ EP0BUF, 0x13040
	.equ EP1BUF, 0x13080
	.equ REPORT, 0x130C0
	.equ STACK,  0x13800
	.equ V_MS, 0
	.equ V_STAGE, 4           /* 0〜3。LEDの点滅回数 - 1 */
	.equ V_ADDR, 8            /* 0x100 | 新しいアドレス。ステータス段階の後で反映する */
	.equ V_PTR, 12
	.equ V_LEN, 16
	.equ V_ZLP, 20
	.equ V_STATE, 24          /* 0=待機 1=送信中 2=受信待ち */
	.equ V_DFU, 28            /* 0以外なら、あと何msで書き込みモードへ移るか */
	.equ V_CFG, 32
	.equ V_ZERO, 36           /* 常に0。GET_STATUSなどの返事 */

	/* MUSBのレジスタ番号 */
	.equ FADDR, 0
	.equ POWER, 1
	.equ INTRTX1, 2
	.equ INTRUSB, 6
	.equ INTRTX1E, 7
	.equ INTRTX2E, 8
	.equ INTRRX1E, 9
	.equ INTRRX2E, 10
	.equ INTRUSBE, 11
	.equ INDEX, 14
	.equ TXMAXP, 0x10
	.equ CSR0, 0x11
	.equ TXCSR2, 0x12
	.equ COUNT0, 0x16

	.macro WREG reg, val
	r0 = \reg
	r1 = \val
	call musb_write
	.endm

