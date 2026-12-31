/* サンプル: 呼吸するライト。LEDがゆっくり明るくなり、暗くなるのを、電源を切るまで繰り返す。
   ユーザープログラムのひな形として使える。先頭の設定と最後のループを、作りたいものに替える。

   ビルド:   python tools/build.py firmware/user_breath/user_breath.s
   書き込み: python tools/light.py app firmware/user_breath/build/code.bin

   ブートローダーとの約束
   - ブートローダーが先に動き、約3秒後（PCがいなければ約1秒後）に _start へ来る。割り込みは禁止されている。
   - ウォッチドッグが約4秒で働く。4秒以内ごとにROMの0x117FC4を呼ぶ。呼ばずに固まると、リセットされて書き込みモードへ移る。
   - 0x117FC4を呼ぶと r0〜r3 は壊れるものとして扱う。
   書き換えたいときは、USBに挿し直してから light.py app を実行する。 */
	.equ PORTB, 0x1E5040          /* +0 出力の値、+8 向き（1=入力） */
	.equ PORTC, 0x1E5080
	.equ ROM_WDT_CLR, 0x117FC4
	.equ LED_B, 0x08              /* PB3。3本は基板で束ねてあり、Lowで点灯する */
	.equ LED_C, 0x30              /* PC4, PC5 */
	.equ N_B, 0xFFFFFFF7          /* LED_B 以外のビット */
	.equ N_C, 0xFFFFFFCF

	.equ N, 64                    /* 明るさの段階。点灯時間は STEP×段階の2乗（目には、このほうがなめらかに見える） */
	.equ STEP, 8
	.equ PERIOD, 33000            /* 1回の点灯＋消灯の長さ。STEP×N×N より大きくする。約5msなので、ちらつかない */
	.equ REPEAT, 4                /* 1段階で繰り返す回数。増やすと、ゆっくりになる */

	/* 今の明るさ r5 で REPEAT 回光らせる。
	   出力の値は0のままで、向きだけを切り替える。出力=点灯、入力=消灯なので、束ねた3本がぶつからない */
	.macro show
	r13 = REPEAT
1:	call r10                      /* ウォッチドッグに「動いている」と伝える */
	r0 = [r8+8]
	r1 = N_B
	r0 &= r1
	[r8+8] = r0
	r0 = [r9+8]
	r1 = N_C
	r0 &= r1
	[r9+8] = r0                   /* 点灯 */
	r4 = r5
2:	r4 += -1
	if (r4 != 0) goto 2b
	r0 = [r8+8]
	r0 |= LED_B
	[r8+8] = r0
	r0 = [r9+8]
	r0 |= LED_C
	[r9+8] = r0                   /* 消灯 */
	r4 = PERIOD
	r4 -= r5
3:	r4 += -1
	if (r4 != 0) goto 3b
	r13 += -1
	if (r13 != 0) goto 1b
	.endm

	.text
	.globl _start
_start:
	cli
	sp = 0x11200
	ssp = 0x11200
	r8 = PORTB
	r9 = PORTC
	r10 = ROM_WDT_CLR
	/* 出力の値を0にしておく（まだ入力なので、光らない） */
	r0 = [r8+8]
	r0 |= LED_B
	[r8+8] = r0
	r0 = [r9+8]
	r0 |= LED_C
	[r9+8] = r0
	r0 = [r8+0]
	r1 = N_B
	r0 &= r1
	[r8+0] = r0
	r0 = [r9+0]
	r1 = N_C
	r0 &= r1
	[r9+0] = r0

	r5 = STEP                     /* 点灯時間 = STEP×1の2乗 */
	r6 = STEP*3                   /* 次の段階との差。1,4,9,16… の差は 3,5,7… */
loop:
	r7 = N-1
up:	r5 += r6
	r6 += STEP*2
	show
	r7 += -1
	if (r7 != 0) goto up
	r7 = N-1
down:	r6 += -STEP*2
	r5 -= r6
	show
	r7 += -1
	if (r7 != 0) goto down
	goto loop
