/* マイクの電源と、録音の開始。mic_power を1回呼び、r0=t_start で regs_write を呼ぶと、音が ADC_BUF へ書かれ始める。
   N個届くたびに ADC_CON(AUDIO+0x40)のbit 7が1になる。受け取ったら ADC_SRN(AUDIO+0x58)にNを書き、ADC_CONのbit 6に1を書く */
/* 表のとおりにレジスタを書く。r0=表。1行は、番地、残すビット、1にするビット。番地が0なら終わり、1ならr0の分だけ(3つ目、ms)待つ */
regs_write:
	[--sp] = {rets, r4}
	r4 = r0
1:	r1 = [r4++=4]
	r2 = [r4++=4]
	r3 = [r4++=4]
	if (r1 == 0) goto 9f
	if (r1 == 1) goto 2f
	r0 = [r1+0]
	r0 &= r2
	r0 |= r3
	[r1+0] = r0
	goto 1b
2:	r0 = r3
	call delay_ms
	goto 1b
9:	{pc, r4} = [sp++]

/* マイクの電源と増幅器を入れる。値は純正プログラムが書くものと同じ */
mic_power:
	r0 = t_power
	goto regs_write
	.balign 4
t_power:
	.long AUDIO + 0x40, 0, 0
	.long DAA_CON0, 0xFFE03FFF, 0x001C4000
	.long DAA_CON3, 0xFFFFFFBF, 0
	.long DAA_CON2, 0xFFFFFFFF, 0x00080000        /* 音声回路の基準電圧と電源 */
	.long DAA_CON0, 0xFFFFFFFF, 0x00000060
	.long ADA_CON2, 0, 0x00180000
	.long ADA_CON0, 0xFBFFF81F, 0x22000009        /* マイクの電源 */
	.long 1, 0, 50
	.long DAA_CON1, 0xFFFFEFFF, 0
	.long ADA_CON0, 0, 0xE1F0F800                 /* 増幅器 */
	.long ADA_CON1, 0, 0x032EF600 + GAIN
	.long ADA_CON2, 0, 0x08180000
	.long PORTA + 0x08, 0xFFFFFFFF, 0x06          /* PA1=マイクの信号、PA2=マイクの電源。アナログで使う */
	.long PORTA + 0x0C, 0xFFFFFFF9, 0
	.long PORTA + 0x10, 0xFFFFFFF9, 0
	.long PORTA + 0x14, 0xFFFFFFF9, 0
	.long ADA_CON0, 0, 0xE3F0FF4B
	.long 0, 0, 0
t_start:
	.long AUDIO + 0x40, 0, 0
	.long AUDIO + 0x44, 0, ADC_BUF
	.long AUDIO + 0x48, 0, N * 2
	.long AUDIO + 0x4C, 0, N
	.long AUDIO + 0x50, 0, 0
	.long AUDIO + 0x54, 0, 0
	.long AUDIO + 0x40, 0, 0x08010B2A             /* 下位4ビットの10が16kHz */
	.long AUDIO + 0x40, 0xFFFFFFFF, 0x10          /* 開始 */
	.long 0, 0, 0
