/* 内蔵発振器(LRC)基準のクロック、SOFによる補正、ROMの直接呼び出しで使う番地と変数 */
	.ifndef PLL_HI
	.equ PLL_HI, 0x3F403000       /* PLL_CON1の倍率以外のビット。音声回路を使うときは bit 30 も1にする */
	.endif
	.equ V_FRAME, 40              /* 前回読んだフレーム番号(下位8ビット) */
	.equ V_F0, 44                 /* 数え始めのフレーム番号。-1なら次の変わり目から始める */
	.equ V_T0, 48
	.equ V_WIN, 52                /* 何フレーム数えるか。最初は8、次から64 */
	.equ V_MULT, 56               /* 今の倍率 */
	.equ V_LAST, 60               /* 前回SOFを確認した時刻 */

	/* REPORT の追加分 */
	.equ R_MULT0, 20              /* 工場補正値から決めた倍率 */
	.equ R_MULT, 24
	.equ R_ADJ, 28                /* 直した回数 */
	.equ R_WIN, 32                /* 64フレームを数え終えた回数 */
	.equ R_LAST, 36               /* 64フレームの長さ(48MHzで3,072,000になるはず)。最新、最小、最大 */
	.equ R_MIN, 40
	.equ R_MAX, 44
	.equ R_EFUSE, 48
	.equ R_LOST, 52               /* フレームが飛んだ、または長さがおかしかった回数 */
	.equ R_OSC, 56                /* 水晶の波の数。増えなければ水晶は止まっている */
	.equ R_GAP, 60                /* 確認の間隔の最小値(48MHzの波の数) */

	.equ TIMER2, 0x1E0600         /* LSBクロック(48MHz)で数え続ける */
	.equ TIMER4, 0x1E0800         /* 水晶を数え続ける */
	.equ TIMER3, 0x1E0700         /* 読み出し用ローダーが割り込み7番で使う。処理は0x12934にあり、この版が上書きする */
	.equ IRQ_CFG0, 0x10F100       /* 割り込み0〜7番の許可と優先度(4ビットずつ) */
	.equ FRAME1, 12
	.equ ROM_P33_AND, 0x117D50
	.equ ROM_P33_RX, 0x117D5C
	.equ ROM_SLAVE, 0x115460      /* usb_slave_mode。戻らない */
	.equ ROM_BSS, 0x113C0         /* 0x160バイト */
	.equ ROM_SSP, 0x10CA0         /* ROMの割り込み用スタック */
	.equ ROM_USP, 0x110A0         /* ROMの通常の処理用スタック。書き込みモードから来たので、sp はこちらを指す */
	.equ ROM_ARGS, 0x31BFC        /* +4 水晶の周波数 +8 システムの周波数 */
	.equ GAP, 576                 /* 前の確認からこれ(12us)より長くたっていたら、SOFの時刻を信用しない */
