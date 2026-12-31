/* クロックと待ち時間。RAMで実行すること(フラッシュ実行中にPLLを変えると止まる) */
/* ---- クロック: 内蔵RCへ退避 -> 水晶とPLLを設定 -> 48MHz ---- */
clock_init:
	[--sp] = {rets, r5, r4}
	r5 = CLOCK
	r0 = [r5+0xC]
	r0 |= 3                       /* 内蔵RC(高速)を動かす */
	[r5+0xC] = r0
	csync
	nop
	nop
	nop
	r1 = 0xFFFFFE03               /* メイン=RC、水晶入力=BT_OSC、テスト出力なし */
	r0 &= r1
	r0 |= 3
	[r5+0xC] = r0
	csync
	nop
	nop
	nop
	r0 = [r5+0x40]                /* PLLを止める */
	r1 = 0xFFFFFFFC
	r0 &= r1
	[r5+0x40] = r0
	r0 = 0x02                     /* 水晶発振回路 */
	r1 = 0x10
	r4 = ROM_P33_OR
	call r4
	r4 = WLA
	r0 = 0x01000000
	[r4+0] = r0
	r0 = 0xF0000706
	[r4+8] = r0
	r0 = 0xB7199CC2
	[r4+4] = r0
	r0 |= 1
	[r4+4] = r0
	r0 = 20                       /* 発振が安定するまで */
	call delay_ms
	r4 = 0x34400008               /* 8MHz / 4 = 2MHz を基準にする。基準は水晶 */
	[r5+0x40] = r4
	r0 = 0x3F8030EE               /* 2MHz x 240 = 480MHz */
	[r5+0x44] = r0
	r0 = 4
	[r5+0x58] = r0
	r4 |= 1
	[r5+0x40] = r4
	r0 = 200                      /* 10us */
	call delay_ticks
	r4 |= 2
	[r5+0x40] = r4
	r0 = 3200                     /* 160us */
	call delay_ticks
	r0 = [r5+0x10]                /* USB = PLL 48MHz */
	r1 = 0xFFFFFFFC
	r0 &= r1
	[r5+0x10] = r0
	r0 = [r5+0x14]                /* システム = 192MHz / 4 */
	r1 = 0x7FFFFFC0
	r0 &= r1
	r0 |= 0x20
	[r5+0x14] = r0
	r0 = [r5+8]                   /* HSBとLSBは分周なし */
	r1 = 0xFFFFF800
	r0 &= r1
	[r5+8] = r0
	csync
	r0 = [r5+0xC]                 /* メイン = PLL */
	r1 = 0x1C0
	r0 |= r1
	[r5+0xC] = r0
	csync
	nop
	nop
	nop
	r0 = 50
	call delay_ms
	{pc, r5, r4} = [sp++]

/* r0ミリ秒待つ(内蔵RC基準なので正確ではない) */
delay_ms:
	[--sp] = {rets, r4}
	r4 = r0
1:	r0 = 20000
	call delay_ticks
	r4 += -1
	if (r4 != 0) goto 1b
	{pc, r4} = [sp++]

/* 内蔵RCでr0クロック待つ。r0〜r2を壊す */
delay_ticks:
	r1 = TIMER0
	r2 = 0x4000
	[r1+0] = r2
	r2 = 0
	[r1+4] = r2
	[r1+8] = r0
	r2 = 0xD
	[r1+0] = r2
1:	r0 = [r1+0]
	if ((r0 & 0x8000) == 0) goto 1b
	r2 = 0x4000
	[r1+0] = r2
	rts

timer_init:
	r1 = TIMER1
	r0 = 0x4000
	[r1+0] = r0
	r0 = 0
	[r1+4] = r0
	r0 = 48000
	[r1+8] = r0
	r0 = 0x4001
	[r1+0] = r0
	rts

