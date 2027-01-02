/* サンプル: 音声で操作するメディアキー。「コンピューター」と言うとLEDが点灯し、5秒以内のコマンドを聞き取って、PCへメディアキーを送る。
   PCからは、メディアキーのあるキーボードと、様子を表示するCOMポートの2つに見える。COMポートは開かなくてもよい。

   ビルド:   python firmware/user_voicekey/make.py    (学習した重みを埋め込み、C言語の部分と合わせて build/code.bin を作る)
   書き込み: python tools/light.py app firmware/user_voicekey/build/code.bin
   使い方、自分の声での学習、言葉とキーの変え方は docs/voice.md

   この中は、起動、USB、クロック。認識、判定、LED、キーの送信、COMポートに出す文は app.c。COMポートからの命令の説明も app.c にある。
   1200bpsで開くと書き込みモードへ移る。ブートローダーとの約束は firmware/user_breath/user_breath.s の説明を見る。 */
	.equ PLL_HI, 0x7F403000       /* bit 30は音声回路のクロック */
	.equ CDC_LINE_STATE, 1
	.equ CDC_OWN_NAME, 1
	.equ CDC_COMPOSITE, 1
	.equ CDC_HID, 1
	.macro CDC_NAME
	.byte 'v',0, 'o',0, 'i',0, 'c',0, 'e',0, ' ',0, 'k',0, 'e',0, 'y',0, 's',0
	.endm
	.macro MORE_REQUESTS
	r1 = 0x0A21                   /* SET_IDLE。変化したときだけ送る方式なので、何もしない */
	if (r0 == r1) goto ack
	r2 = 1
	r1 = 0x02A1                   /* GET_IDLE */
	if (r0 == r1) goto send_zero
	r1 = 0x01A1                   /* GET_REPORT。どのキーも押していないと答える */
	if (r0 == r1) goto send_zero
	r1 = 0x0102                   /* CLEAR_FEATURE(端点) */
	if (r0 == r1) goto clear_ep
	.endm
	.include "../common/defs.inc"
	.include "../common/lrc_defs.inc"
	.include "../common/cdc_defs.inc"
	.equ VARS_WORDS, 0x46
	.equ V_DTR, 0x110             /* PCがCOMポートを開いていれば1 */
	.equ V_KEYRST, 0x114          /* 1なら、キーの端点を初期化した。app.c が「離した」を送り直す */
	.equ KEY_EP, 3
	.equ KEY_BUF, 0x13200         /* キーの状態。1バイト */
	.equ N, 320                   /* 1回に受け取る個数。20ms */
	.equ ADC_BUF, 0x14000         /* A/D変換器が書く場所。N×2個の輪 */
	.equ GAIN, 8
	.equ BLOB, 0x18000            /* C言語の部分。先頭に、app、app_byte、0にする範囲の始まりと終わりの番地が並ぶ */
	.include "../common/mic_defs.inc"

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
	r0 = BLOB                     /* C言語の部分もRAMへ写し、その後ろの変数を0にする */
	r1 = __blob_load
	r2 = (blob_end - blob_start + 3) / 4
2:	r3 = [r1++=4]
	[r0++=4] = r3
	r2 += -1
	if (r2 != 0) goto 2b
	r1 = BLOB
	r0 = [r1+8]
	r2 = [r1+12]
	r3 = 0
3:	if (r0 >= r2) goto 4f
	[r0++=4] = r3
	goto 3b
4:	csync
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
	call mic_power
	r0 = t_start
	call regs_write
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
2:	r5 = BLOB
	r5 = [r5+0]
	call r5                       /* app。音が届いていれば認識の計算もするので、長いと10msほどかかる */
	call cdc_poll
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

cdc_byte:                             /* 届いた1文字を、C言語の app_byte に渡す */
	[--sp] = {rets, r4}
	r4 = BLOB
	r4 = [r4+4]
	call r4
	{pc, r4} = [sp++]

line_state:                           /* PCがCOMポートを開いたか閉じた */
	r0 = r6 & 1
	[r7+V_DTR] = r0
	goto ack

/* ---- キーの端点。送る処理は app.c の key_task ---- */
more_config:                          /* SET_CONFIGURATION */
	[--sp] = {rets}
	r1 = USB
	r0 = [r1+0]
	r2 = 0xFFBFFFFF               /* 端点3を使う */
	r0 &= r2
	[r1+0] = r0
	r0 = KEY_BUF
	[r1+0x30] = r0
	call key_reset
	{pc} = [sp++]
key_reset:
	[--sp] = {rets}
	r0 = KEY_EP
	call cdc_tx_reset
	r0 = 1
	[r7+V_KEYRST] = r0
	{pc} = [sp++]
clear_ep:
	r0 = EP0BUF
	r0 = b[r0+4] (u)
	r1 = 0x80 + KEY_EP
	if (r0 != r1) goto clear_halt
	call key_reset
	goto ack

	.include "../common/mic.inc"

	.include "../common/clock.inc"

	.include "../common/lrc.inc"

	.include "../common/usb.inc"

/* ---- ディスクリプタ。読むだけなので、フラッシュに置いたままにする ---- */
	.text
	.balign 4
d_device:                             /* 複合機器。VID/PIDは試作用の番号。製品には使わない */
	.byte 18, 1, 0x10, 0x01, 0xEF, 2, 1, 64, 0xFE, 0xCA, 0x08, 0x40, 0x00, 0x01, 1, 2, 0, 1
d_config:
	.byte 9, 2, d_config_end - d_config, 0, 3, 1, 0, 0x80, 200
	.byte 8, 11, 0, 2, 2, 2, 1, 0         /* 番号0と1はCOMポート */
	.byte 9, 4, 0, 0, 1, 2, 2, 1, 0
	.byte 5, 0x24, 0, 0x10, 0x01
	.byte 5, 0x24, 1, 0, 1
	.byte 4, 0x24, 2, 2
	.byte 5, 0x24, 6, 0, 1
	.byte 7, 5, 0x82, 3, 8, 0, 100
	.byte 9, 4, 1, 0, 2, 0x0A, 0, 0, 0
	.byte 7, 5, 0x01, 2, 64, 0, 0
	.byte 7, 5, 0x81, 2, 64, 0, 0
	.byte 9, 4, 2, 0, 1, 3, 0, 0, 0       /* 番号2はメディアキー(HID) */
d_hid:
	.byte 9, 0x21, 0x11, 0x01, 0, 1, 0x22, d_report_end - d_report, 0
	.byte 7, 5, 0x80 + KEY_EP, 3, 8, 0, 10
d_config_end:
d_report:                             /* 1バイト。bit 0から順に、app.c の ACT の並び */
	.byte 0x05, 0x0C, 0x09, 0x01, 0xA1, 0x01      /* Consumer Control */
	.byte 0x15, 0x00, 0x25, 0x01, 0x75, 0x01
	.include "keys.inc"                           /* キーの番号。make.py が words.txt から作る */
	.byte 0xC0
d_report_end:
	.balign 4

	.section .data,"aw"
blob_start:
	.incbin "BLOB_FILE"
	.balign 4
blob_end:
