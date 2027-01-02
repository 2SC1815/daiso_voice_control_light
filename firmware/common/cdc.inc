/* 仮想COMポート(CDC ACM)の部分。usb.inc から読み込まれる。使う側は先に CDC と、次の2つを用意する。
     cdc_byte: 1文字届くたびに呼ばれる。r0=文字。r0〜r3は壊してよい
     V_LINE などの変数(cdc_defs.inc)
   主処理は1msごとに cdc_poll を呼ぶ。返事は r0=番地、r1=長さ(1〜64)にして cdc_send を呼ぶ。前の返事が残っていれば、新しいほうに替わる。
   端点の扱いは、マスクROMの書き込みモード(usb_g_bulk_read, msd_mcu2usb, usb_g_ep_config)と同じ手順。 */

/* 1つの端点を初期化する。r0〜r3を壊す */
cdc_tx_reset:                         /* r0=端点番号 */
	[--sp] = {rets}
	r1 = r0
	r0 = INDEX
	call musb_write
	WREG TXMAXP, 0xFF
	WREG CSR0, 0x48               /* INDEXが0以外ではTXCSRL。トグルとFIFOを消す */
	WREG TXCSR2, 0
	WREG INDEX, 0
	{pc} = [sp++]
cdc_rx_reset:                         /* 端点1の受信 */
	[--sp] = {rets}
	WREG INDEX, 1
	WREG RXMAXP, 0xFF
	WREG RXCSRL, 0x90             /* トグルとFIFOを消す */
	WREG RXCSRH, 0
	WREG INDEX, 0
	{pc} = [sp++]

cdc_config:                           /* SET_CONFIGURATION */
	[--sp] = {rets, r4}
	r0 = 0
	[r7+V_RLEN] = r0
	r4 = USB
	r0 = EP1BUF
	[r4+0x20] = r0                /* 端点1の送信 */
	r0 = CDC_RXBUF
	[r4+0x24] = r0                /* 端点1の受信 */
	r0 = CDC_NOTIFY
	[r4+0x28] = r0                /* 端点2の送信(状態の通知。使わないので、常にNAKを返す) */
	r0 = 1
	call cdc_tx_reset
	call cdc_rx_reset
	r0 = 2
	call cdc_tx_reset
	.ifdef CDC_COMPOSITE
	call more_config
	.endif
	{pc, r4} = [sp++]

clear_halt:                           /* CLEAR_FEATURE(端点)。PCはトグルを0に戻すので、こちらも合わせる */
	r0 = EP0BUF
	r0 = b[r0+4] (u)
	if (r0 == 1) goto 1f
	r0 = r0 & 0x7F
	if (r0 == 0) goto ack
	if (r0 > 2) goto stall
	call cdc_tx_reset
	goto ack
1:	call cdc_rx_reset
	goto ack

get_line:
	r1 = VARS + V_LINE
	r2 = 7
	goto send
set_line:
	if (r5 != 7) goto stall
	r0 = 2
	[r7+V_STATE] = r0
	r1 = 0x40                     /* SETUPを受け取った。次はデータ */
	goto setup_csr

/* SET_LINE_CODINGのデータ。通信速度は記録するだけ。1200bpsなら書き込みモードへ移る */
rx_data:
	[--sp] = {rets, r5, r4}
	r0 = COUNT0
	call musb_read
	if (r0 != 7) goto 1f
	r1 = EP0BUF
	r2 = [r1+0]
	[r7+V_LINE] = r2
	r3 = [r1+4]
	[r7+V_LINE+4] = r3
	r0 = 1200
	if (r2 != r0) goto 1f
	r0 = 50                       /* PCへの返事が終わるまで待ってから移る */
	[r7+V_DFU] = r0
1:	r0 = 0
	[r7+V_STATE] = r0
	r1 = 0x48
	call csr0_write
	{pc, r5, r4} = [sp++]

cdc_send:                             /* r0=番地 r1=長さ */
	[r7+V_RPTR] = r0
	[r7+V_RLEN] = r1
	rts

/* 届いた文字を処理し、返事があれば送る */
cdc_poll:
	[--sp] = {rets, r6-r4}
	r0 = [r7+V_CFG]
	if (r0 == 0) goto 9f
	WREG INDEX, 1
	r0 = RXCSRL
	call musb_read
	r6 = r0
	if ((r0 & 1) == 0) goto 3f    /* 何も届いていない */
	r0 = COUNT0                   /* INDEXが0以外では、受信した長さ */
	call musb_read
	r5 = r0
	r0 = 64
	if (r5 > r0) goto 2f
	r4 = CDC_RXBUF
1:	if (r5 == 0) goto 2f
	r0 = b[r4++=1] (u)
	call cdc_byte
	r5 += -1
	goto 1b
2:	r1 = r6 & 0x8B                /* 受け取り終えた。次を受けられるようにする */
	r1 |= 0x10
	r0 = RXCSRL
	call musb_write
3:	r5 = [r7+V_RLEN]
	if (r5 == 0) goto 8f
	r0 = CSR0
	call musb_read
	if ((r0 & 1) != 0) goto 8f    /* 前の返事をPCがまだ取っていない */
	r1 = [r7+V_RPTR]
	r2 = EP1BUF
	r3 = r5
4:	r0 = b[r1++=1] (u)
	b[r2++=1] = r0
	r3 += -1
	if (r3 != 0) goto 4b
	csync
	r0 = USB
	[r0+0xC] = r5
	r0 = 0
	[r7+V_RLEN] = r0
	WREG CSR0, 1                  /* 送ってよい */
8:	WREG INDEX, 0
9:	{pc, r6-r4} = [sp++]

/* ---- ディスクリプタ ---- */
	.balign 4
	.ifndef CDC_COMPOSITE         /* 組み合わせるときは、使う側が d_device と d_config を用意する */
d_device:                             /* VID/PIDは試作用の番号。製品には使わない */
	.byte 18, 1, 0x10, 0x01, 2, 0, 0, 64, 0xFE, 0xCA, CDC_PID & 0xFF, CDC_PID >> 8, 0x00, 0x01, 1, 2, 0, 1
d_config:
	.byte 9, 2, d_config_end - d_config, 0, 2, 1, 0, 0x80, 200
	.byte 9, 4, 0, 0, 1, 2, 2, 1, 0       /* 制御用 */
	.byte 5, 0x24, 0, 0x10, 0x01
	.byte 5, 0x24, 1, 0, 1
	.byte 4, 0x24, 2, 2
	.byte 5, 0x24, 6, 0, 1
	.byte 7, 5, 0x82, 3, 8, 0, 100
	.byte 9, 4, 1, 0, 2, 0x0A, 0, 0, 0    /* データ用 */
	.byte 7, 5, 0x01, 2, 64, 0, 0
	.byte 7, 5, 0x81, 2, 64, 0, 0
d_config_end:
	.endif
d_str0:
	.byte 4, 3, 0x09, 0x04
d_str1:
	.byte d_str2 - d_str1, 3
	.byte 'v',0, 'o',0, 'i',0, 'c',0, 'e',0, '-',0, 'l',0, 'i',0, 'g',0, 'h',0, 't',0
d_str2:
	.byte d_str_end - d_str2, 3
	.ifdef CDC_OWN_NAME
	CDC_NAME
	.else
	.byte 'C',0, 'O',0, 'M',0, ' ',0, 'l',0, 'i',0, 'g',0, 'h',0, 't',0
	.endif
d_str_end:
