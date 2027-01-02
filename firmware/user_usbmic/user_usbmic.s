/* サンプル: USBマイク。PCから標準のマイクとして見えるので、録音や通話のソフトでそのまま使える。水晶なしで動く。
   音は16kHz、16ビット、モノラル。PCが録音している間だけ、マイクを動かしてLEDを点灯する。

   ビルド:   python tools/build.py firmware/user_usbmic/user_usbmic.s
   書き込み: python tools/light.py app firmware/user_usbmic/build/code.bin

   マイクのほかに、設定用のCOMポートも現れる。命令は1行に1つ。大文字で書き、改行で終える
     G8                    マイクの増幅の設定。0〜14(最初は8)          "OK"
     I                     名前、命令の版、周波数を返す                 "VLUSB 01 16000"
     C                     音が足りなかった、または余った回数(16進数)   "= 00000000"
     R 1E19E0 / W 1E19E4 032EF608    レジスタを読む / 音声回路のレジスタを書く
   できないときは "NG" を返す。1200bpsで開くと書き込みモードへ移るので、挿し直さずに次のプログラムを書ける。
   python tools/try_usbmic.py --cmd G10 のようにしても送れる。

   音の流れ: A/D変換器がRAMへ書く → 10msごとに160個を受け取る(mic_poll) → 1msごとに16個を送る(iso_poll)
   PCとライトの時計は少しずれているので、たまり具合を見て、ときどき15個か17個を送る。
   音を自分で処理するときは、mic_poll の中を変える。
   ブートローダーとの約束は firmware/user_breath/user_breath.s の説明を見る。 */
	.equ PLL_HI, 0x7F403000       /* bit 30は音声回路のクロック。クロックの補正のたびに書くので、ここで1にしておく */
	.equ CDC_COMPOSITE, 1
	.equ CDC_OWN_NAME, 1
	.macro CDC_NAME
	.byte 'U',0, 'S',0, 'B',0, ' ',0, 'm',0, 'i',0, 'c',0
	.endm
	.macro MORE_REQUESTS
	r1 = 0x0B01                   /* SET_INTERFACE。PCが録音を始めるときと終えるときに来る */
	if (r0 == r1) goto set_interface
	r1 = 0x0A81                   /* GET_INTERFACE */
	if (r0 == r1) goto get_interface
	r1 = 0x0102                   /* CLEAR_FEATURE(端点) */
	if (r0 == r1) goto clear_ep
	.endm
	.include "../common/defs.inc"
	.include "../common/lrc_defs.inc"
	.include "../common/cdc_defs.inc"
	.equ VARS_WORDS, 0x4B
	.equ V_ON, 0x110              /* 1ならPCが録音中 */
	.equ V_LOST, 0x114            /* 音が足りなかった、または余った回数 */
	.equ V_WR, 0x118              /* FIFOに書いた合計と、読んだ合計(バイト) */
	.equ V_RD, 0x11C
	.equ V_LLEN, 0x120            /* 受け取り中の命令の長さ */
	.equ V_READY, 0x124           /* 1なら、FIFOに十分たまって送り始めた */
	.equ V_ADJ, 0x128             /* 次に送る個数の増減(バイト)。-2、0、2 */
	.equ LINE, 0x131C0            /* 受け取り中の命令(32バイト) */
	.equ REPLY, 0x131E0           /* レジスタの値の返事(12バイト) */
	.equ ISO_BUF, 0x13200         /* 次に送る音 */

	.equ N, 160                   /* 1回に受け取る個数。10ms */
	.equ ADC_BUF, 0x14000         /* A/D変換器が書く場所。N×2個の輪 */
	.equ FIFO, 0x18000            /* PCへ送る順番待ち。番地は大きさの倍数にする */
	.equ FIFO_SIZE, 0x800
	.equ TARGET, N * 4            /* 受け取った直後に、たまっていてほしい量(バイト)。20ms分 */
	.equ MARGIN, 48               /* これ以上ずれたら、送る個数を変える */
	.equ GAIN, 8                  /* 増幅の最初の設定。純正と同じ */
	.equ ISO_EP, 3

	.include "../common/mic_defs.inc"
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
	call mic_power
	call usb_init
	r7 = VARS
main_loop:
	call usb_poll                 /* PCからの問い合わせに答える */
	call sof_poll                 /* PCが1msごとに出す合図で、クロックを直す */
	call iso_poll                 /* 音を1ms分ずつ送る */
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
2:	r0 = [r7+V_CFG]               /* PCにまだ認識されていないか、切り離された */
	if (r0 != 0) goto 3f
	call mic_stop
3:	call mic_poll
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

/* ---- LED。出力の値は0のままで、向きだけを切り替える。出力=点灯、入力=消灯 ---- */
led_init:
	[--sp] = {rets}
	call led_off
	r1 = PORTB
	r0 = [r1+0]
	r3 = N_B
	r0 &= r3
	[r1+0] = r0
	r1 = PORTC
	r0 = [r1+0]
	r3 = N_C
	r0 &= r3
	[r1+0] = r0
	{pc} = [sp++]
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

/* ---- マイク ---- */
	.include "../common/mic.inc"

mic_start:
	[--sp] = {rets}
	call iso_reset                /* 前の録音の残りを消す */
	r0 = [r7+V_WR]                /* FIFOを空にして、ためるところから始める */
	[r7+V_RD] = r0
	r0 = 0
	[r7+V_READY] = r0
	[r7+V_ADJ] = r0
	r0 = 1
	[r7+V_ON] = r0
	r0 = t_start
	call regs_write
	call led_on
	{pc} = [sp++]

mic_stop:
	[--sp] = {rets}
	r0 = 0
	[r7+V_ON] = r0
	r1 = AUDIO
	[r1+0x40] = r0
	call led_off
	{pc} = [sp++]

/* N個たまっていたら、FIFOへ入れる */
mic_poll:
	[--sp] = {rets, r6-r4}
	r0 = [r7+V_ON]
	if (r0 == 0) goto 9f
	r4 = AUDIO
	r0 = [r4+0x40]
	if ((r0 & 0x80) == 0) goto 9f
	r5 = [r4+0x54]                /* r5 = 届いた音の番地 */
	r5 = r5 << 1
	r0 = ADC_BUF
	r5 += r0
	r6 = [r7+V_WR]                /* いつも4の倍数 */
	r3 = N / 2
1:	r0 = [r5++=4]                 /* 2個ずつ写す */
	r1 = FIFO_SIZE - 1
	r1 &= r6
	r2 = FIFO
	r1 += r2
	[r1+0] = r0
	r6 += 4
	r3 += -1
	if (r3 != 0) goto 1b
	[r7+V_WR] = r6
	r0 = N                        /* 受け取ったと伝える */
	[r4+0x58] = r0
	r0 = [r4+0x40]
	r0 |= 0x40
	[r4+0x40] = r0
	r0 = [r7+V_RD]
	r1 = r6 - r0                  /* r1 = たまっている量。PCの読み取りが速ければ減り、遅ければ増える */
	r0 = TARGET * 2
	if (r1 > r0) goto 3f
	r2 = 0
	r0 = TARGET + MARGIN
	if (r1 <= r0) goto 2f
	r2 = 2
2:	r0 = TARGET - MARGIN
	if (r1 >= r0) goto 4f
	r2 = 0xFFFFFFFE
4:	[r7+V_ADJ] = r2
	goto 9f
3:	r0 = TARGET                   /* PCが読んでいない。古い音を捨てる */
	r6 = r6 - r0
	[r7+V_RD] = r6
	r0 = [r7+V_LOST]
	r0 += 1
	[r7+V_LOST] = r0
9:	{pc, r6-r4} = [sp++]

/* ---- PCへ1msごとに送る ---- */
/* 前の音をPCが取り終えたら、すぐに次の1ms分を用意する。PCは1msに1回取りに来るので、約1msの余裕がある */
iso_poll:
	r0 = [r7+V_ON]
	if (r0 != 0) goto 1f
	rts
1:	[--sp] = {rets, r6-r4}
	WREG INDEX, ISO_EP
	r0 = CSR0                     /* INDEXが0以外ではTXCSRL */
	call musb_read
	if ((r0 & 1) != 0) goto 9f    /* まだ取っていない */
	r4 = ISO_BUF
	r5 = [r7+V_RD]
	r6 = [r7+V_WR]
	r6 = r6 - r5                  /* r6 = たまっている量 */
	r0 = [r7+V_READY]
	if (r0 != 0) goto 3f
	r0 = TARGET
	if (r6 < r0) goto 6f
	r0 = 1
	[r7+V_READY] = r0
3:	r3 = [r7+V_ADJ]
	r3 += 32                      /* r3 = 送る長さ */
	r0 = 0
	[r7+V_ADJ] = r0
	if (r6 < r3) goto 5f
	r6 = r3
4:	r0 = FIFO_SIZE - 1
	r0 &= r5
	r1 = FIFO
	r0 += r1
	r1 = h[r0+0] (u)
	h[r4++=2] = r1
	r5 += 2
	r3 += -2
	if (r3 != 0) goto 4b
	[r7+V_RD] = r5
	goto 8f
5:	r0 = 0                        /* 足りない。無音を送りながら、ためなおす */
	[r7+V_READY] = r0
	r0 = [r7+V_LOST]
	r0 += 1
	[r7+V_LOST] = r0
6:	r6 = 32
	r0 = 0
	r3 = 8
7:	[r4++=4] = r0
	r3 += -1
	if (r3 != 0) goto 7b
8:	csync
	r0 = USB
	[r0+0x14] = r6                /* 端点3の長さ。書くと、ISO_BUFからUSBの回路へ写される */
	WREG CSR0, 1                  /* 送ってよい */
9:	WREG INDEX, 0
	{pc, r6-r4} = [sp++]

/* ---- USBの問い合わせ(標準のマイクの分) ---- */
more_config:                          /* SET_CONFIGURATION。値はJieliのSDKのusb_g_ep_configと同じ */
	[--sp] = {rets}
	call mic_stop
	r1 = USB
	r0 = [r1+0]
	r2 = 0xFFBFFFFF               /* 端点3を使う */
	r0 &= r2
	[r1+0] = r0
	r0 = ISO_BUF
	[r1+0x30] = r0
	call iso_reset
	{pc} = [sp++]

iso_reset:                            /* 送信待ちの音を消し、アイソクロナス転送にする */
	[--sp] = {rets}
	r0 = ISO_EP
	call cdc_tx_reset
	WREG INDEX, ISO_EP
	WREG CSR0, 0
	WREG TXCSR2, 0x40             /* アイソクロナス転送 */
	WREG INDEX, 0
	{pc} = [sp++]

set_interface:                        /* r6=設定の番号(0=止める、1=録音する) */
	r0 = EP0BUF
	r0 = b[r0+4] (u)
	if (r0 == 3) goto 1f
	if (r0 > 3) goto stall
	if (r6 != 0) goto stall
	goto ack
1:	if (r6 == 0) goto 2f
	if (r6 != 1) goto stall
	call mic_start
	goto ack
2:	call mic_stop
	goto ack

get_interface:
	r0 = EP0BUF
	r0 = b[r0+4] (u)
	r2 = 1
	if (r0 != 3) goto send_zero
	r1 = VARS + V_ON
	goto send

clear_ep:
	r0 = EP0BUF
	r0 = b[r0+4] (u)
	r1 = 0x80 + ISO_EP            /* この方式に止まる状態はない */
	if (r0 == r1) goto ack
	goto clear_halt

	.include "../common/mic_cmd.inc"

/* ---- ディスクリプタ。読むだけなので、フラッシュに置いたままにする(RAMの本体は4KBまで) ---- */
	.text
	.balign 4
d_device:                             /* 複合機器。VID/PIDは試作用の番号。製品には使わない */
	.byte 18, 1, 0x10, 0x01, 0xEF, 2, 1, 64, 0xFE, 0xCA, 0x06, 0x40, 0x00, 0x01, 1, 2, 0, 1
d_config:
	.byte 9, 2, d_config_end - d_config, 0, 4, 1, 0, 0x80, 200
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
	.byte 8, 11, 2, 2, 1, 1, 0, 0         /* 番号2と3はマイク */
	.byte 9, 4, 2, 0, 0, 1, 1, 0, 2
d_ac:
	.byte 9, 0x24, 1, 0x00, 0x01, d_ac_end - d_ac, 0, 1, 3
	.byte 12, 0x24, 2, 1, 0x01, 0x02, 0, 1, 0, 0, 0, 0    /* 入口: マイク、1チャンネル */
	.byte 9, 0x24, 3, 2, 0x01, 0x01, 0, 1, 0              /* 出口: USB */
d_ac_end:
	.byte 9, 4, 3, 0, 0, 1, 2, 0, 0       /* 止まっているとき */
	.byte 9, 4, 3, 1, 1, 1, 2, 0, 0       /* 録音しているとき */
	.byte 7, 0x24, 1, 2, 1, 0x01, 0x00
	.byte 11, 0x24, 2, 1, 1, 2, 16, 1, 0x80, 0x3E, 0x00   /* 1チャンネル、16ビット、16000Hz */
	.byte 9, 5, 0x80 + ISO_EP, 5, 34, 0, 1, 0, 0          /* アイソクロナス、非同期、最大17個 */
	.byte 7, 0x25, 1, 0, 0, 0, 0
d_config_end:
	.balign 4
	.section .ram,"ax"

	.include "../common/clock.inc"

	.include "../common/lrc.inc"

	.include "../common/usb.inc"
