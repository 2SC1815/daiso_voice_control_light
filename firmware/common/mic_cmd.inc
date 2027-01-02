/* COMポートからの命令。意味は firmware/user_usbmic の説明を見る。MIC_STREAM は、音をCOMポートで送るプログラムのための切り替えで、ここでは使わない */
/* ---- PCから1文字届いた。r0=文字。改行まで LINE にためる ---- */
cdc_byte:
	[--sp] = {rets, r5, r4}
	r1 = [r7+V_LLEN]
	r2 = LINE
	r2 += r1
	if (r0 == 13) goto 1f
	if (r0 == 10) goto 1f
	if (r1 == 32) goto 9f         /* 長すぎる。改行が来たときに NG を返す */
	b[r2+0] = r0
	r1 += 1
	[r7+V_LLEN] = r1
	goto 9f
1:	if (r1 == 0) goto 9f          /* CRとLFが続いたとき */
	r0 = 0
	[r7+V_LLEN] = r0
	r3 = 32
	if (r1 == r3) goto ng
	b[r2+0] = r0
	r4 = LINE
	r0 = b[r4++=1] (u)
	if (r1 != 1) goto 2f          /* 引数のない命令は、ちょうど1文字 */
	if (r0 == 'I') goto c_info
	.ifdef MIC_STREAM
	if (r0 == 'S') goto c_start
	if (r0 == 'E') goto c_stop
	.else
	if (r0 == 'C') goto c_count
	.endif
	goto ng
2:	if (r0 == 'G') goto c_gain
	if (r0 == 'R') goto c_read
	if (r0 == 'W') goto c_write
ng:
	r0 = s_ng
	goto 8f
ok:
	r0 = s_ok
8:	r1 = 4
	.ifdef MIC_STREAM
say:                                  /* r0=文字列 r1=長さ。空きがなければ何も返さない */
	r2 = [r7+V_WR]
	r3 = [r7+V_RD]
	r2 = r2 - r3
	r3 = FIFO_SIZE - 128
	if (r2 > r3) goto 9f
	call fifo_put
9:	{pc, r5, r4} = [sp++]
	.else
say:                                  /* r0=文字列 r1=長さ */
	call cdc_send
9:	{pc, r5, r4} = [sp++]
	.endif

c_info:
	r0 = s_info
	r1 = 16
	goto say
	.ifdef MIC_STREAM
c_start:
	r0 = [r7+V_ON]                /* 送っている途中なら、そのまま続ける */
	if (r0 != 0) goto ok
	call mic_start
	goto ok
c_stop:
	call mic_stop
	goto ok
	.else
c_count:
	r0 = [r7+V_LOST]
	goto say_hex
	.endif

c_gain:
	call hex
	if (r1 == 0) goto ng
	if (r2 != 0) goto ng
	r1 = 15
	if (r0 < r1) goto 1f
	r0 += -6                      /* 10〜14を16進数として読んだ分を直す */
	r1 = 10
	if (r0 < r1) goto ng
	r1 = 14
	if (r0 > r1) goto ng
1:	if (r0 == 15) goto ng
	r1 = ADA_CON1
	r2 = [r1+0]
	r3 = 0xFFFFFFE0
	r2 &= r3
	r2 |= r0
	[r1+0] = r2
	goto ok

c_read:
	call hex
	if (r1 == 0) goto ng
	if (r2 != 0) goto ng
	if ((r0 & 3) != 0) goto ng
	r1 = 0x1E0000
	if (r0 < r1) goto ng
	r1 = 0x1E6000
	if (r0 >= r1) goto ng
	r0 = [r0+0]
say_hex:
	r1 = REPLY                    /* "= " と16進数8けたと改行 */
	r2 = 0x3D
	b[r1++=1] = r2
	r2 = 0x20
	b[r1++=1] = r2
	r3 = 8
1:	r2 = r0 >> 28
	r0 = r0 << 4
	r4 = 10
	if (r2 < r4) goto 2f
	r2 += 7
2:	r2 += 48
	b[r1++=1] = r2
	r3 += -1
	if (r3 != 0) goto 1b
	r2 = 13
	b[r1++=1] = r2
	r2 = 10
	b[r1++=1] = r2
	r0 = REPLY
	r1 = 12
	goto say

c_write:                              /* 書けるのは音声回路だけ。LEDや電源のレジスタを誤って書かないため */
	call hex
	if (r1 == 0) goto ng
	if (r2 != 0x20) goto ng
	if ((r0 & 3) != 0) goto ng
	r5 = r0
	r1 = DAA_CON0
	if (r5 < r1) goto ng
	r1 = 0x1E1A00
	if (r5 < r1) goto 1f
	r1 = AUDIO
	if (r5 < r1) goto ng
	r1 = AUDIO + 0x80
	if (r5 >= r1) goto ng
1:	call hex
	if (r1 == 0) goto ng
	if (r2 != 0) goto ng
	[r5+0] = r0
	goto ok

/* r4から16進数を読む。前の空白は飛ばす。r0=値、r1=けた数(8を超えたら0)、r2=次の文字。r4は次の文字の次へ進む */
hex:
	r0 = 0
	r1 = 0
1:	r2 = b[r4++=1] (u)
	if (r2 != 0x20) goto 2f
	if (r1 == 0) goto 1b
	goto 5f
2:	r3 = r2 - 48
	if (r2 < 48) goto 5f
	if (r3 < 10) goto 3f
	if (r2 < 65) goto 5f
	r3 = r2 - 55
	if (r3 > 15) goto 5f
3:	r0 = r0 << 4
	r0 |= r3
	r1 += 1
	goto 1b
5:	if (r1 < 9) goto 6f
	r1 = 0
6:	rts

	.balign 4
s_info:
	.ifdef MIC_STREAM
	.ascii "VLMIC 01 16000\r\n"
	.else
	.ascii "VLUSB 01 16000\r\n"
	.endif
s_ok:
	.ascii "OK\r\n"
s_ng:
	.ascii "NG\r\n"
