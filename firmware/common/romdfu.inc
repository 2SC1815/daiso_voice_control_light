/* クロックとUSBの線はそのままで、マスクROMの書き込みモードを呼ぶ。戻らない。
   先にD+のプルアップを外し、ほかの割り込みを止めておく。sp は通常の処理用(usp)であること */
	r0 = 0x4000
	r1 = TIMER1
	[r1+0] = r0
	r1 = TIMER2
	[r1+0] = r0
	r1 = TIMER4
	[r1+0] = r0
	r0 = ROM_BSS                  /* ROMが起動時に消す変数を、同じように消す */
	r1 = 0
	r2 = 0x160 / 4
1:	[r0++=4] = r1
	r2 += -1
	if (r2 != 0) goto 1b
	r2 = ROM_ARGS
	r0 = 8000000
	[r2+4] = r0
	r0 = 48000000
	[r2+8] = r0
	r4 = ROM_WDT_CLR
	call r4
	r0 = ROM_IRQ_NEST
	r1 = 0
	[r0+0] = r1
	ssp = ROM_SSP                 /* 同じ場所にすると、割り込みが通常の処理の退避データを壊す */
	sp = ROM_USP
	csync                         /* 割り込みは、ROMがUSBの処理を登録した後に自分で許可する */
	r4 = ROM_SLAVE
	call r4
1:	goto 1b
