/* サンプル: 仮想COMポートのライト。水晶なしで動く。
   PCからはCOMポートに見える。A を受けると点灯して "ON"、B を受けると消灯して "OFF" を返す。小文字でもよい。ほかの文字は無視する。
   通信速度は、1200以外ならどれでもよい。1200bpsで開くと書き込みモードへ移るので、挿し直さずに次のプログラムを書ける。

   ビルド:   python tools/build.py firmware/user_com/user_com.s
   書き込み: python tools/light.py app firmware/user_com/build/code.bin

   作り替えるときは、最後の cdc_byte（文字を受けたときの処理）を変える。
   ブートローダーとの約束は firmware/user_breath/user_breath.s の説明を見る。 */
	.include "../common/defs.inc"
	.include "../common/lrc_defs.inc"
	.include "../common/cdc_defs.inc"
	.equ VARS_WORDS, 0x44
	.equ PORTB, 0x1E5040          /* +0 出力の値、+8 向き（1=入力） */
	.equ PORTC, 0x1E5080
	.equ LED_B, 0x08              /* PB3。3本は基板で束ねてあり、Lowで点灯する */
	.equ LED_C, 0x30              /* PC4, PC5 */
	.equ N_B, 0xFFFFFFF7
	.equ N_C, 0xFFFFFFCF

/* ---- フラッシュで動く部分。クロックを変えるので、本体をRAMへ写してから動かす ---- */
	.text
	.globl _start
_start:
	cli
	sp = STACK
	ssp = STACK
	r0 = ROM_IRQ_NEST             /* ROMの関数に割り込みを許可させない */
	r1 = 1
	[r0+0] = r1
	r0 = ram_start
	r1 = __ram_load
	r2 = (ram_end - ram_start + 3) / 4
1:	r3 = [r1++=4]
	[r0++=4] = r3
	r2 += -1
	if (r2 != 0) goto 1b
	csync
	r0 = ram_start
	goto r0

	.section .ram,"ax"
	.globl ram_start
ram_start:
	r1 = IRQ_CFG0                 /* 起動時にROMが登録した割り込みを止める。例外(1番)だけ残す */
	r0 = [r1+0]
	r0 = r0 & 0xF0
	[r1+0] = r0
	r0 = 0
	[r1+4] = r0
	[r1+8] = r0
	r0 = 0x80                     /* ウォッチドッグ: 有効、約4秒、リセット。固まると、ブートローダーが書き込みモードへ移す */
	r1 = 0x5C
	r4 = ROM_P33_TX
	call r4
	r0 = VARS
	r1 = 0
	r2 = VARS_WORDS
1:	[r0++=4] = r1
	r2 += -1
	if (r2 != 0) goto 1b
	r7 = VARS                     /* 以後、r7 は変えない */
	r0 = 115200                   /* 通信速度の最初の値。115200、8ビット、パリティなし */
	[r7+V_LINE] = r0
	r0 = 0x00080000
	[r7+V_LINE+4] = r0
	r0 = REPORT
	r1 = 0xFFFFFFFF
	[r0+R_MIN] = r1
	[r0+R_GAP] = r1
	[r7+V_F0] = r1
	r1 = 8
	[r7+V_WIN] = r1
	call led_init
	call clock_lrc
	r0 = 100
	call delay_ms
	call timer_init
	r1 = TIMER2                   /* LSBクロック(48MHz)で数え続ける */
	r0 = 0x4000
	[r1+0] = r0
	r0 = 0
	[r1+4] = r0
	r0 = 0xFFFFFFFF
	[r1+8] = r0
	r0 = 0x4001
	[r1+0] = r0
	call usb_init
	r7 = VARS
main_loop:
	call usb_poll                 /* PCからの問い合わせに答える */
	call sof_poll                 /* PCが1msごとに出す合図で、クロックを直す */
	r1 = TIMER1
	r0 = [r1+0]
	if ((r0 & 0x8000) == 0) goto main_loop
	r0 = 0x4001
	[r1+0] = r0
	call tick
	goto main_loop

/* ---- 1msごとの処理 ---- */
tick:
	[--sp] = {rets, r5, r4}
	r4 = [r7+V_MS]
	r4 += 1
	[r7+V_MS] = r4
	r0 = r4 & 0x7F
	if (r0 != 0) goto 1f
	r5 = ROM_WDT_CLR              /* ウォッチドッグに「動いている」と伝える */
	call r5
1:	r0 = [r7+V_DFU]
	if (r0 == 0) goto 2f
	r0 += -1
	[r7+V_DFU] = r0
	if (r0 == 0) goto leave
2:	call cdc_poll
	{pc, r5, r4} = [sp++]

/* 書き込みモードへ。抜けたように見せてからリセットする。ブートローダーが書いた起動要求 "JDFU" がRAMに残っているので、あとはブートローダーが移す */
leave:
	r1 = USB_IO
	r0 = [r1+0]
	r2 = 0xFFFFFF0F
	r0 &= r2
	r2 = 0xE3C
	r0 |= r2
	[r1+0] = r0
	r0 = 300
	call delay_ms
	r1 = CLOCK
	r0 = [r1+0]
	r0 |= 0x10
	[r1+0] = r0
1:	goto 1b

/* ---- LED。出力の値は0のままで、向きだけを切り替える。出力=点灯、入力=消灯 ---- */
led_init:
	r1 = PORTB
	r2 = PORTC
	r0 = [r1+8]
	r0 |= LED_B
	[r1+8] = r0
	r0 = [r2+8]
	r0 |= LED_C
	[r2+8] = r0
	r0 = [r1+0]
	r3 = N_B
	r0 &= r3
	[r1+0] = r0
	r0 = [r2+0]
	r3 = N_C
	r0 &= r3
	[r2+0] = r0
	rts
led_on:
	r1 = PORTB
	r0 = [r1+8]
	r3 = N_B
	r0 &= r3
	[r1+8] = r0
	r1 = PORTC
	r0 = [r1+8]
	r3 = N_C
	r0 &= r3
	[r1+8] = r0
	rts
led_off:
	r1 = PORTB
	r0 = [r1+8]
	r0 |= LED_B
	[r1+8] = r0
	r1 = PORTC
	r0 = [r1+8]
	r0 |= LED_C
	[r1+8] = r0
	rts

/* ---- PCから1文字届いた。r0=文字 ---- */
cdc_byte:
	[--sp] = {rets}
	r0 = r0 & 0xDF                /* 小文字を大文字にそろえる */
	if (r0 == 'A') goto 1f
	if (r0 == 'B') goto 2f
	{pc} = [sp++]
1:	call led_on
	r0 = s_on
	r1 = 4
	goto 3f
2:	call led_off
	r0 = s_off
	r1 = 5
3:	call cdc_send
	{pc} = [sp++]
s_on:
	.ascii "ON\r\n"
s_off:
	.ascii "OFF\r\n"
	.balign 4

	.include "../common/clock.inc"

	.include "../common/lrc.inc"

	.include "../common/usb.inc"
