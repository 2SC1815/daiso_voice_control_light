/* 水晶を使わないクロックと、SOFによる補正。RAMで実行すること。clock.inc の delay_ms, delay_ticks を使う。r7=VARS */
/* ---- チップの工場補正値(eFuseのページ1、4バイト)を読む。起動プログラムの0x12152と同じ手順 ---- */
efuse_read:
	[--sp] = {rets, r9-r4}
	r5 = 0
	r6 = 0
1:	r4 = ROM_P33_TX
	r0 = 0xB0
	r1 = 0x40
	call r4
	r0 = 0xB1
	r1 = r6 >> 1
	r1 |= 0x82
	call r4
	r0 = 1000                     /* 50us */
	call delay_ticks
	r4 = ROM_P33_RX
	r0 = 0xB2
	call r4
	r8 = r0
	r4 = ROM_P33_AND
	r0 = 0xB1
	r1 = 0xFD
	call r4
	r0 = r8 & 0xFF
	r0 <<= r6
	r5 |= r0
	r6 += 8
	if (r6 != 32) goto 1b
	r0 = r5
	{pc, r9-r4} = [sp++]

/* ---- 水晶を止め、内蔵発振器を基準に 480MHz -> 48MHz を作る。起動プログラムの0x12222〜と同じ設定 ---- */
clock_lrc:
	[--sp] = {rets, r6-r4}
	r5 = CLOCK
	r0 = [r5+0xC]
	r0 |= 3                       /* 内蔵RC(高速)へ退避 */
	[r5+0xC] = r0
	csync
	nop
	nop
	nop
	r1 = 0xFFFFFE03
	r0 &= r1
	r0 |= 3
	[r5+0xC] = r0
	csync
	nop
	nop
	nop
	r0 = [r5+0x40]
	r1 = 0xFFFFFFFC
	r0 &= r1
	[r5+0x40] = r0
	r4 = WLA                      /* 水晶発振回路を止める */
	r0 = [r4+4]
	r0 |= 1
	r0 ^= 1
	[r4+4] = r0
	r0 = 0x02
	r1 = 0xEF
	r4 = ROM_P33_AND
	call r4
	r4 = ROM_P33_TX               /* 内蔵発振器 */
	r0 = 0x14
	r1 = 0x10
	call r4
	r0 = 0x13
	r1 = 0x91
	call r4
	r0 = [r5+0x14]
	r1 = 0x80000000
	r0 |= r1
	[r5+0x14] = r0
	r0 = 0xA6
	r1 = 4
	r4 = ROM_P33_OR
	call r4
	r0 = 2
	call delay_ms
	r4 = 0x38400200               /* 基準は内蔵発振器の8倍 */
	[r5+0x40] = r4
	r0 = 4
	[r5+0x58] = r0
	call efuse_read
	r1 = REPORT
	[r1+R_EFUSE] = r0
	r2 = r0 >> 22                 /* 符号1ビット+大きさ9ビット。全部1なら未設定 */
	r0 = 1875
	r3 = 1023
	if (r2 == r3) goto 2f
	r3 = 0x1FF
	r3 &= r2
	if ((r2 & 0x200) == 0) goto 1f
	r0 = r0 - r3
	goto 2f
1:	r0 += r3
2:	[r1+R_MULT0] = r0
	call mult_set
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
	r1 = 0xFFFFFFC0
	r0 &= r1
	r0 |= 0x20
	[r5+0x14] = r0
	r0 = [r5+8]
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
	{pc, r6-r4} = [sp++]

mult_slew:                            /* r0=倍率。動いているPLLを、20usごとに1段ずつ変える */
	[--sp] = {rets, r5, r4}
	r5 = r0
1:	r4 = [r7+V_MULT]
	if (r4 == r5) goto 3f
	r0 = r4 + 1
	if (r4 < r5) goto 2f
	r0 = r4 + -1
2:	call mult_set
	r0 = 400
	call delay_ticks
	goto 1b
3:	{pc, r5, r4} = [sp++]

mult_set:                             /* r0=倍率。r1〜r3を壊す */
	[r7+V_MULT] = r0
	r1 = REPORT
	[r1+R_MULT] = r0
	r0 += -2
	r1 = 0x3F403000
	r0 |= r1
	r1 = CLOCK
	[r1+0x44] = r0
	rts

/* ---- SOFの間隔を数え、倍率を直す ---- */
sof_poll:
	[--sp] = {rets, r9-r4}
	r0 = FRAME1
	call musb_read
	r8 = REPORT
	r2 = TIMER2
	r6 = [r2+4]                   /* r6 = 今の時刻 */
	r1 = [r7+V_LAST]
	[r7+V_LAST] = r6
	r5 = r6 - r1                  /* r5 = 前の確認からの時間 */
	r1 = [r8+R_GAP]
	if (r5 >= r1) goto 1f
	[r8+R_GAP] = r5
1:	r1 = [r7+V_FRAME]
	if (r0 == r1) goto 9f
	[r7+V_FRAME] = r0
	r1 = GAP
	if (r5 > r1) goto 9f          /* ほかの処理で遅れた。次の変わり目を使う */
	r9 = r0
	r1 = [r7+V_F0]
	r2 = 0xFFFFFFFF
	if (r1 == r2) goto 8f
	r0 = r0 - r1
	r0 = r0 & 0xFF
	r4 = [r7+V_WIN]
	if (r0 < r4) goto 9f
	r1 = r4 << 1                  /* 予定より多くても、2倍までなら実際の数で計算する */
	if (r0 > r1) goto 7f
	r4 = r0
	r1 = [r7+V_T0]
	r5 = r6 - r1                  /* r5 = 数えた長さ、r4 = フレーム数 */
	r0 = 43200                    /* 1フレームが48000±10%から外れたら捨てる。最初の8フレームで1つ数え違えると12.5%ずれる */
	r0 = r0 * r4
	if (r5 < r0) goto 6f
	r0 = 52800
	r0 = r0 * r4
	if (r5 > r0) goto 6f
	if (r4 != 64) goto 3f         /* 長さの記録は、ちょうど64フレームのときだけ */
	r0 = [r8+R_WIN]
	r0 += 1
	[r8+R_WIN] = r0
	[r8+R_LAST] = r5
	r0 = [r8+R_MIN]
	if (r5 >= r0) goto 1f
	[r8+R_MIN] = r5
1:	r0 = [r8+R_MAX]
	if (r5 <= r0) goto 3f
	[r8+R_MAX] = r5
3:	r0 = r5
	r1 = r4
	r2 = [r7+V_MULT]
	call mult_calc
	r1 = [r7+V_MULT]
	if (r0 == r1) goto 4f
	call mult_slew
	r0 = [r8+R_ADJ]
	r0 += 1
	[r8+R_ADJ] = r0
	r0 = 0                        /* 直した後の長さだけで最小と最大を取り直す */
	[r8+R_MAX] = r0
	r0 = 0xFFFFFFFF
	[r8+R_MIN] = r0
	[r7+V_F0] = r0                /* 次の変わり目から数え直す */
	r0 = 64
	[r7+V_WIN] = r0
	goto 9f
4:	r0 = 64
	[r7+V_WIN] = r0
	goto 8f
6:	r0 = [r8+R_MULT0]             /* 長さがおかしい。前の補正が誤りかもしれないので、最初の倍率からやり直す */
	call mult_slew
	r0 = 8
	[r7+V_WIN] = r0
	r9 = 0xFFFFFFFF               /* 次の変わり目から数える */
7:	r0 = [r8+R_LOST]
	r0 += 1
	[r8+R_LOST] = r0
8:	[r7+V_F0] = r9
	[r7+V_T0] = r6
9:	{pc, r9-r4} = [sp++]

/* r0=数えた長さ r1=フレーム数 r2=今の倍率 -> r0=新しい倍率。ずれが0.6段未満なら変えない */
mult_calc:
	[--sp] = {rets, r6-r4}
	r4 = r0 >> 6                  /* 数えた長さ / 64 */
	r5 = 750                      /* 48000 / 64 */
	r5 = r5 * r1                  /* 正しい長さ / 64 */
	r3 = r4 - r5
	if (r4 >= r5) goto 1f
	r3 = r5 - r4
1:	r3 = r3 * r2                  /* ずれ(段) = r3 * r2 / r5 */
	r0 = 5
	r3 = r3 * r0
	r0 = 3
	r0 = r0 * r5
	if (r3 >= r0) goto 2f
	r0 = r2
	goto 3f
2:	r0 = r2 * r5
	r1 = r4 >> 1
	r0 += r1
	r0 = r0 / r4 (u)
3:	{pc, r6-r4} = [sp++]
