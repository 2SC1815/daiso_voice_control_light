/* RP2040からISPで0x10000のRAMへ送り、水晶なしでUSBの書き込みモードに入れる。RAMだけで動き、フラッシュには書かない。
   1. テストモードを抜ける(MODE_CON=0)。ここまではISPのクロックで動く。
      続いて、届いたプログラム全体のCRC16を、末尾に付けた値(tools/bin2h.py --crc)と比べる。違えば、少し待ってリセットし、RP2040の再送を待つ。
   2. ISPで飛ばされるROMの初期化(_start、_user_mode、main の前半)を、同じ順に行う。
   3. あとは水晶なし版のブートローダー(bootloader)のRAM部分と同じ。書き込みモード移行要求(3=ISP)を付けて渡すので、
      PCに認識されて周波数を直すと、自動でROMの書き込みモードへ移る。60秒PCがいなければ、リセットして普段どおり起動する。 */
	.equ ISP, 1
	.equ CRC_REG, 0x1E3504        /* 0x6EA5を書くと、MODE_CONを書き換えられる */
	.equ MODE_CON, 0x1E0100
	.equ ROM_INIT1, 0x116148      /* startup_init1: P33、例外の登録、ウォッチドッグ、内蔵フラッシュの電源 */
	.equ ROM_OSC, 0x11642E        /* osc_clk_init。発振回路の電源の設定を含む。水晶は、後で clock_lrc が止める */
	.equ ROM_CON_SET, 0x116086    /* P33_CON_SET(番地, 位置, 幅, 値) */
	.equ ROM_PUTCHAR, 0x31CDC     /* ROMの文字出力の関数。何もしない ut_empty にする */
	.equ ROM_UT_EMPTY, 0x11732A
	.include "../bootloader/bootloader.s"

	.text
	.globl _start
_start:
	cli
	sp = STACK
	ssp = STACK
	r1 = CRC_REG
	r0 = 0x6EA5
	[r1+0] = r0
	r2 = MODE_CON
	r0 = 0
	[r2+0] = r0
	csync
	nop
	nop
	nop
	r0 = 0
	[r1+0] = r0
	r1 = CLOCK                    /* 内蔵RCで動かす。ROMの switch_to_hrc_asm と同じ */
	r0 = [r1+0xC]
	r0 |= 3
	[r1+0xC] = r0
	nop
	nop
	nop
	r2 = 0xFFFFFEFF
	r0 &= r2
	[r1+0xC] = r0
	r0 = 0x10000                  /* 最後まで正しく届いたかを調べる */
	r1 = __ram_load
	r2 = ram_end - ram_start
	r1 += r2
	r5 = r1
	r1 = r1 - r0
	r4 = ROM_CRC16
	call r4
	r1 = [r5+0]
	r2 = CRC_REG                  /* 計算の結果がMODE_CONの鍵と同じ値になる場合に備えて消す */
	r3 = 0
	[r2+0] = r3
	if (r0 == r1) goto image_ok
	r2 = 800000                   /* 約0.35秒。RP2040が失敗と判断し、鍵を送り始めるのを待つ */
1:	r2 += -1
	if (r2 != 0) goto 1b
	r1 = CLOCK
	r0 = [r1+0]
	r0 |= 0x10
	[r1+0] = r0
1:	goto 1b
image_ok:
	r0 = ram_start                /* ROMのスタックや変数と重なるので、先に写す */
	r1 = __ram_load
	r2 = (ram_end - ram_start + 3) / 4
1:	r3 = [r1++=4]
	[r0++=4] = r3
	r2 += -1
	if (r2 != 0) goto 1b
	csync
	usp = STACK                   /* ROMの _start と同じ手順で、通常の処理のモードに移る */
	r0 = 0
	psr = r0
	rete = r0
	retx = r0
	rets = r0
	reti = user
	rti
user:
	r4 = ROM_INIT1                /* この中で割り込みが許可されるが、登録されているのは例外だけ(ROMの起動時と同じ) */
	call r4
	cli
	r0 = ROM_IRQ_NEST             /* この先は、ROMの関数に割り込みを許可させない */
	r1 = 1
	[r0+0] = r1
	r4 = ROM_OSC
	call r4
	r1 = ROM_PUTCHAR
	r0 = ROM_UT_EMPTY
	[r1+0] = r0
	r4 = ROM_P33_TX
	r0 = 0x72
	r1 = 0x10
	call r4
	r0 = 0x72
	r1 = 1
	call r4
	r0 = 5                        /* ROMが書き込みモードの前に行う電圧の設定 */
	r1 = 0
	r2 = 3
	r3 = 6
	r4 = ROM_CON_SET
	call r4
	r8 = 0                        /* ユーザープログラムは調べない */
	r9 = 3                        /* 書き込みモード移行要求。3=ISP */
	r0 = ram_start
	goto r0
