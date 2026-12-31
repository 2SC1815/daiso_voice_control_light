/* ダイソー音声ライト(VB6816D / Jieli BR25) ブートローダー 水晶なし・D+ボタン対応版
   0x01000のセクタに1回だけ書き、以後は触らない。ユーザープログラムは0x02000から(tools/light.py app で書く)。
   起動の流れ:
   1. 前回の起動要求(RAMの0x10884の8バイト)と、0x02000のヘッダ("JLUP"、長さ、CRC)を調べる。
   2. 内蔵発振器(LRC)を基準にクロックを作り、D+ボタンを調べる(VDDIO -> 1〜1.5kΩ -> ボタン -> D+)。水晶は使わない。
   3. USBでPCにつながるか試し、SOFで周波数を直す。
      - PCから書き込み要求が来るか、書き込みモード移行要求(ボタン、または前回の起動要求が "JDFU")があれば、書き込みモードへ移る。
      - PCがいない、または書き込み要求が来なければ、ユーザープログラムへ移る。
      - ユーザープログラムが壊れていれば移らずに待つ。
   書き込みモードへは、リセットせずにマスクROMの usb_slave_mode を直接呼ぶ。リセットして入る方法は水晶が要る。
   ユーザープログラムへは、直接起動要求 "JRUN" を書いてリセットし、次の起動で直接移る。クロックもUSBも起動直後と同じ状態で始まる。
   保険: 移る直前に、書き込みモード移行要求 "JDFU" を書く。ユーザープログラムが固まってウォッチドッグでリセットされるか、
        自分でリセットするか、戻ってくると、ブートローダーが書き込みモードへ移す。
   GPIOには触らない。使うのはUSBの2本だけ。 */

	.equ HOST_MS, 1000            /* PCからのバスリセットを待つ時間 */
	.equ WANT_MS, 10000           /* 書き込みモード移行要求があるとき、PCを待つ時間 */
	.equ ENUM_MS, 10000           /* バスリセットの後、認識が終わるのを待つ時間。ふだん0.4秒、遅いと4秒以上かかる */
	.equ READY_MS, 3000           /* 認識の後、書き込み要求を待つ時間 */
	.equ LIMIT_MS, 60000          /* ユーザープログラムがないとき。過ぎたら、認識済みなら書き込みモードへ、でなければ最初からやり直す */
	.equ BTN_ALL, 640             /* ボタンを調べる回数。0.1msごと */
	.equ BTN_ON, 50               /* 続けてこの回数High(5ms)なら、押されている */
	.equ OFF_MS, 300              /* D+がこの時間Lowのままなら、PCが「抜けた」と気づいたとみなす */

	.include "../common/defs.inc"
	.include "../common/lrc_defs.inc"
	.equ V_USER, 0x100            /* 1=ユーザープログラムが正しい */
	.equ V_SEEN, 0x104            /* 前回見た段階 */
	.equ V_DEAD, 0x108            /* この時刻(ms)になったら移る */
	.equ V_WANT, 0x10C            /* 書き込みモード移行要求。0=なし 1=ボタン 2=前回の起動要求が "JDFU" */
	.equ VARS_WORDS, 0x44

	.equ BOOT_TAG, 0x10884        /* 起動要求(8バイト)。リセット後の起動方法を指定する。ROMも使う場所だが、ROMが知らない値は消されずに残る */
	.equ RUN1, 0x4E55524A         /* "JRUN" 直接起動要求。PCを待たずにユーザープログラムへ移る */
	.equ RUN2, 0xB1AAADB5         /* その反転 */
	.equ DFU1, 0x5546444A         /* "JDFU" 書き込みモード移行要求 */
	.equ DFU2, 0xAAB9BBB5
	.equ ROM_CRC16, 0x117FB8
	.equ USER, 0x1E00F00          /* フラッシュ0x02000。+0 "JLUP" +4 長さ +8 CRC16 +0x20 本体 */
	.equ USER_MAGIC, 0x50554C4A
	.equ USER_MAX, 0x7BFE0        /* 0x7DFFFまで */

	.ifndef ISP
/* ---- フラッシュで動く部分 ---- */
	.text
	.globl _start
_start:
	cli
	sp = STACK
	ssp = STACK
	r0 = ROM_IRQ_NEST             /* ROMの関数に割り込みを許可させない。起動時のROMの割り込みが残っているため。ユーザープログラムにもこのまま渡す */
	r1 = 1
	[r0+0] = r1
	r4 = BOOT_TAG
	r5 = [r4+0]
	r6 = [r4+4]
	r0 = 2                        /* ブートローダー自身が固まったら、水晶を使うROMの書き込みモードへ。前の起動要求もここで消える */
	r4 = ROM_SET_BOOT
	call r4
	r4 = ROM_WDT_CLR
	call r4
	r9 = 0
	r0 = DFU1
	if (r5 != r0) goto 1f
	r0 = DFU2
	if (r6 != r0) goto check
	r9 = 2
	goto check
1:	r0 = RUN1
	if (r5 != r0) goto check
	r0 = RUN2
	if (r6 != r0) goto check
	r1 = BOOT_TAG                 /* 直接起動。先に "JDFU" を書くので、戻るか、固まるか、リセットすると、次は書き込みモードへ移る */
	r0 = DFU1
	[r1+0] = r0
	r0 = DFU2
	[r1+4] = r0
	r4 = USER + 0x20
	call r4
	cli
	r1 = CLOCK
	r0 = [r1+0]
	r0 |= 0x10
	[r1+0] = r0
1:	goto 1b

check:                                /* r8 = ユーザープログラムが正しいか */
	r8 = 0
	r5 = USER
	r0 = [r5+0]
	r1 = USER_MAGIC
	if (r0 != r1) goto 2f
	r1 = [r5+4]
	if (r1 == 0) goto 2f
	r0 = USER_MAX
	if (r1 > r0) goto 2f
	r0 = r5 + 0x20
	r4 = ROM_CRC16
	call r4
	r1 = [r5+8]
	if (r0 != r1) goto 2f
	r8 = 1
2:	r0 = ram_start
	r1 = __ram_load
	r2 = (ram_end - ram_start + 3) / 4
1:	r3 = [r1++=4]
	[r0++=4] = r3
	r2 += -1
	if (r2 != 0) goto 1b
	csync
	r0 = ram_start
	goto r0

	.endif
/* ---- ここからRAMで動く。firmware/isp_dfu も、この先をそのまま使う ---- */
	.section .ram,"ax"
	.globl ram_start
ram_start:
	r1 = IRQ_CFG0                 /* 起動時にROMが登録した割り込み(5番、7番など)を止める。例外(1番)だけ残す */
	r0 = [r1+0]
	r0 = r0 & 0xF0
	[r1+0] = r0
	r0 = 0
	[r1+4] = r0
	[r1+8] = r0
	r0 = 0x80                     /* ウォッチドッグ: 有効、約4秒、リセット */
	r1 = 0x5C
	r4 = ROM_P33_TX
	call r4
	r0 = VARS
	r1 = 0
	r2 = VARS_WORDS
1:	[r0++=4] = r1
	r2 += -1
	if (r2 != 0) goto 1b
	r7 = VARS
	[r7+V_USER] = r8
	[r7+V_WANT] = r9
	r0 = REPORT                   /* +0 "JLDFU",版,段階,設定 +8 経過ms +12 バスリセットの時刻ms +16 種類(3=常駐、水晶なし) +17 ユーザープログラム +18 書き込みモード移行要求。+20〜は lrc_defs.inc */
	r1 = 0x46444C4A
	[r0+0] = r1
	r1 = 0x00000155
	[r0+4] = r1
	r1 = 3
	b[r0+16] = r1
	r1 = r8
	b[r0+17] = r1
	r1 = 0xFFFFFFFF
	[r0+R_MIN] = r1
	[r0+R_GAP] = r1
	[r7+V_F0] = r1
	r1 = 8
	[r7+V_WIN] = r1
	call clock_lrc
	call line_mode
	call button
	r1 = [r7+V_WANT]
	r0 = REPORT
	b[r0+18] = r1
	r0 = LIMIT_MS
	if (r8 == 0) goto 2f
	r0 = HOST_MS
	if (r1 == 0) goto 2f
	r0 = WANT_MS
2:	[r7+V_DEAD] = r0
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
	call usb_poll
	call sof_poll
	r1 = TIMER1
	r0 = [r1+0]
	if ((r0 & 0x8000) == 0) goto main_loop
	r0 = 0x4001
	[r1+0] = r0
	call tick
	goto main_loop

	.include "../common/clock.inc"

	.include "../common/lrc.inc"

/* ---- USBの2本を、ただの入力として読む。プルアップを外すので、PCには「抜けた」と見える ---- */
line_mode:
	r1 = USB_IO
	r0 = [r1+0]
	r2 = 0xFFFFFF0F
	r0 &= r2
	r2 = 0xE3C                    /* IO_MODE、入力許可2本、プルダウン2本、向き=入力 */
	r0 |= r2
	[r1+0] = r0
	rts

/* ボタンが押されていれば V_WANT=1。D+がHighでD-がLowの状態が続くかを見る。PCがバスリセット中でも見逃さないよう、約64ms調べる */
button:
	[--sp] = {rets, r5, r4}
	r4 = BTN_ALL
	r5 = 0
1:	r0 = 2000                     /* 0.1ms */
	call delay_ticks
	r1 = USB_IO
	r0 = [r1+4]
	r0 = r0 & 3                   /* bit0=D+ bit1=D- */
	r5 += 1
	if (r0 == 1) goto 2f
	r5 = 0
2:	r0 = BTN_ON
	if (r5 < r0) goto 3f
	r0 = 1
	[r7+V_WANT] = r0
	goto 4f
3:	r4 += -1
	if (r4 != 0) goto 1b
4:	{pc, r5, r4} = [sp++]

/* ---- 1msごとの処理 ---- */
tick:
	[--sp] = {rets, r5, r4}
	r4 = [r7+V_MS]
	r4 += 1
	[r7+V_MS] = r4
	r0 = r4 & 0x7F
	if (r0 != 0) goto 1f
	r5 = ROM_WDT_CLR
	call r5
1:	r0 = [r7+V_DFU]               /* 移ると決めた後は、ほかの時間切れを見ない */
	if (r0 == 0) goto 2f
	r0 += -1
	[r7+V_DFU] = r0
	if (r0 == 0) goto enter_dfu
	goto 9f
2:	r0 = [r7+V_STAGE]             /* 段階が進んだら、待つ時間を延ばす */
	r1 = [r7+V_SEEN]
	if (r0 == r1) goto 5f
	[r7+V_SEEN] = r0
	if (r1 != 0) goto 3f
	r2 = REPORT
	[r2+12] = r4
3:	r2 = [r7+V_WANT]              /* 書き込みモード移行要求があれば、認識された時点で移る。0.2秒は周波数を直す時間 */
	if (r2 == 0) goto 6f
	if (r0 != 3) goto 6f
	r0 = 200
	[r7+V_DFU] = r0
	goto 9f
6:	r2 = [r7+V_USER]
	if (r2 == 0) goto 5f
	if (r0 == 3) goto 4f
	if (r1 != 0) goto 5f
	r2 = ENUM_MS
	r2 += r4
	[r7+V_DEAD] = r2
	goto 5f
4:	r2 = READY_MS
	r2 += r4
	[r7+V_DEAD] = r2
5:	r0 = [r7+V_DEAD]
	if (r4 < r0) goto 9f
	r0 = [r7+V_USER]
	if (r0 != 0) goto run_user
	r0 = [r7+V_STAGE]
	if (r0 == 3) goto enter_dfu
	r4 = 0                        /* PCがいない。起動要求を0にしてリセットし、最初からやり直す */
	r5 = 0
	goto leave
9:	{pc, r5, r4} = [sp++]

/* ---- リセットして移る。戻らない ---- */
run_user:
	r4 = RUN1
	r5 = RUN2
leave:
	call line_mode
	r0 = [r7+V_STAGE]
	if (r0 == 0) goto 1f          /* PCがいなければ待たない */
	r0 = OFF_MS
	call delay_ms
1:	r1 = BOOT_TAG
	[r1+0] = r4
	[r1+4] = r5
	csync
	r1 = CLOCK
	r0 = [r1+0]
	r0 |= 0x10
	[r1+0] = r0
1:	goto 1b

/* ---- マスクROMの書き込みモードを直接呼ぶ。戻らない ---- */
enter_dfu:
	call line_mode
	r5 = 0                        /* ボタンを押している間は、PCには「つながったまま」に見える。離されるまで待つ */
1:	r0 = 1
	call delay_ms
	r4 = ROM_WDT_CLR
	call r4
	r1 = USB_IO
	r0 = [r1+4]
	r0 = r0 & 1
	r5 += 1
	if (r0 == 0) goto 2f
	r5 = 0
2:	r0 = OFF_MS
	if (r5 < r0) goto 1b
	r1 = BOOT_TAG                 /* 書き込みの後のリセットでは、普段どおり起動する */
	r0 = 0
	[r1+0] = r0
	[r1+4] = r0
	.include "../common/romdfu.inc"

	.include "../common/usb.inc"
