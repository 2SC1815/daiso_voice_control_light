/* CDC を定義してから読み込むと、HIDの代わりに仮想COMポートになる(違う部分は cdc.inc)。 */
/* USB(HID)の処理。呼ぶ側は r7=VARS にして usb_poll を繰り返す。PCから書き込み要求を受けると V_DFU に残り時間(ms)が入る */
/* ---- USBコアのレジスタ。応答がなくても約1万回で諦める ---- */
musb_read:                            /* r0=番号 -> r0=値。r1〜r3を壊す */
	r0 |= 0x40
	r1 = 0
	goto musb_go
musb_write:                           /* r0=番号, r1=値。r0〜r3を壊す */
musb_go:
	r0 = r0 << 8
	r0 |= r1
	r1 = USB
	[r1+4] = r0
	csync
	r2 = 10000
1:	r0 = [r1+4]
	if ((r0 & 0x8000) != 0) goto 2f
	r2 += -1
	if (r2 != 0) goto 1b
	r0 = 0
2:	r0 = r0 & 0xFF
	rts

usb_init:
	[--sp] = {rets, r5, r4}
	r1 = IRQ_EN1                  /* USB(9番)の割り込みは使わない */
	r0 = [r1+0]
	r2 = 0xFFFFFF0F
	r0 &= r2
	[r1+0] = r0
	r4 = USB_IO
	r5 = USB
	r0 = [r4+0]
	r1 = 0xFFFFF7FF               /* IO_MODE=0 (USBとして使う) */
	r0 &= r1
	r0 |= 0x1000                  /* SR */
	[r4+0] = r0
	r0 = [r5+0]
	r1 = 0xFFFFBFCA
	r0 &= r1
	[r5+0] = r0
	r1 = 0
	[r5+4] = r1
	r0 |= 1                       /* PHY_ON */
	[r5+0] = r0
	r0 = [r4+0]
	r1 = 0xFFFFFF0F
	r0 &= r1
	r0 |= 0x60                    /* D+プルアップ、D-プルダウン */
	[r4+0] = r0
	r0 = [r5+0]
	r0 |= 0x34                    /* NRST, CID, VBUS */
	[r5+0] = r0
	WREG INTRUSBE, 4
	WREG INTRRX1E, 0
	WREG INTRRX2E, 0
	WREG INTRTX1E, 1
	WREG INTRTX2E, 0
	WREG POWER, 0x40
	r0 = [r5+0]
	r0 |= 0x800                   /* SIEIE */
	[r5+0] = r0
	r0 = EP0BUF
	[r5+0x1C] = r0
	r0 = EP1BUF
	[r5+0x20] = r0
	{pc, r5, r4} = [sp++]

/* stageをr0以上にする */
stage_max:
	r1 = [r7+V_STAGE]
	if (r1 >= r0) goto 1f
	[r7+V_STAGE] = r0
1:	rts

/* ---- USBの処理。何もなければすぐ戻る ---- */
usb_poll:
	[--sp] = {rets, r6-r4}
	r0 = INTRUSB
	call musb_read
	if ((r0 & 4) == 0) goto 1f
	r0 = 0                        /* バスリセット */
	[r7+V_STATE] = r0
	[r7+V_ADDR] = r0
	[r7+V_CFG] = r0
	WREG FADDR, 0
	WREG INTRTX1E, 1
	r0 = 1
	call stage_max
1:	r0 = INTRTX1
	call musb_read
	if ((r0 & 1) == 0) goto poll_end
	r1 = [r7+V_ADDR]              /* SET_ADDRESSのステータス段階が終わった */
	if (r1 == 0) goto 2f
	r0 = 0
	[r7+V_ADDR] = r0
	r1 = r1 & 0x7F
	r0 = FADDR
	call musb_write
2:	WREG INDEX, 0
	r0 = CSR0
	call musb_read
	r6 = r0
	r0 = r6 & 0x24                /* STALLを返し終えた */
	if (r0 == 0) goto 3f
	r0 = 0
	[r7+V_STATE] = r0
	r1 = 0
	call csr0_write
3:	if ((r6 & 0x10) == 0) goto 4f /* PCが転送を打ち切った */
	r0 = 0
	[r7+V_STATE] = r0
	r1 = 0x80
	call csr0_write
4:	r0 = [r7+V_STATE]
	if (r0 != 1) goto 5f
	call tx_next
	goto poll_end
5:	if ((r6 & 1) == 0) goto poll_end
	if (r0 == 2) goto 6f
	call setup
	goto poll_end
6:	call rx_data
poll_end:
	{pc, r6-r4} = [sp++]

csr0_write:                           /* r1=値 */
	r0 = CSR0
	goto musb_write

/* ---- SETUPの処理 ---- */
setup:
	[--sp] = {rets, r6-r4}
	r0 = 2
	call stage_max
	r0 = EP0BUF
	r4 = [r0+0]                   /* wValue << 16 | bRequest << 8 | bmRequestType */
	r5 = [r0+4]                   /* wLength << 16 | wIndex */
	r5 = r5 >> 16
	r6 = r4 >> 16
	r0 = r4.l (u)
	r1 = 0x0680
	if (r0 == r1) goto get_desc
	r1 = 0x0681
	if (r0 == r1) goto get_desc
	r1 = 0x0500
	if (r0 == r1) goto set_addr
	r1 = 0x0900
	if (r0 == r1) goto set_cfg
	r1 = 0x0880
	if (r0 == r1) goto get_cfg
	.ifdef CDC
	CDC_REQUESTS
	.else
	r1 = 0x0921
	if (r0 == r1) goto set_report
	r1 = 0x01A1
	if (r0 == r1) goto get_report
	.endif
	r2 = 2                        /* GET_STATUS: 0を2バイト */
	r1 = 0x0080
	if (r0 == r1) goto send_zero
	r1 = 0x0081
	if (r0 == r1) goto send_zero
	r1 = 0x0082
	if (r0 == r1) goto send_zero
	r2 = 1
	r1 = 0x0A81                   /* GET_INTERFACE */
	if (r0 == r1) goto send_zero
	.ifndef CDC
	r1 = 0x02A1                   /* GET_IDLE */
	if (r0 == r1) goto send_zero
	r1 = 0x0A21                   /* SET_IDLE */
	if (r0 == r1) goto ack
	.endif
	r1 = 0x0B01                   /* SET_INTERFACE */
	if (r0 == r1) goto ack
	r1 = 0x0102                   /* CLEAR_FEATURE(エンドポイント) */
	if (r0 == r1) goto ack
stall:
	r1 = 0x60
	goto setup_csr
ack:
	r1 = 0x48
setup_csr:
	call csr0_write
	{pc, r6-r4} = [sp++]

set_addr:
	r0 = r6 & 0x7F
	r1 = 0x100
	r0 |= r1
	[r7+V_ADDR] = r0
	goto ack

set_cfg:
	r0 = 1
	if (r6 > r0) goto stall
	[r7+V_CFG] = r6
	if (r6 == 0) goto ack
	.ifdef CDC
	call cdc_config
	.else
	WREG INDEX, 1                 /* EP1 IN: 送るものはないので、常にNAKを返す */
	WREG TXMAXP, 0xFF
	WREG CSR0, 0x48               /* INDEX=1ではTXCSR1。トグルとFIFOを消す */
	WREG TXCSR2, 0
	WREG INDEX, 0
	.endif
	r0 = 3
	call stage_max
	goto ack

get_cfg:
	r1 = VARS + V_CFG
	r2 = 1
	goto send
send_zero:
	r1 = VARS + V_ZERO
	goto send

	.ifndef CDC
get_report:
	r0 = 0x0300                   /* Feature、レポートIDなし */
	if (r6 != r0) goto stall
	r1 = REPORT
	r0 = [r7+V_MS]
	[r1+8] = r0
	r0 = [r7+V_STAGE]
	b[r1+6] = r0
	r0 = [r7+V_CFG]
	b[r1+7] = r0
	r2 = 64
	goto send

set_report:
	r0 = 0x0300
	if (r6 != r0) goto stall
	if (r5 == 0) goto stall
	r0 = 64
	if (r5 > r0) goto stall
	r0 = 2
	[r7+V_STATE] = r0
	r1 = 0x40                     /* SETUPを受け取った。次はデータ */
	goto setup_csr
	.endif

get_desc:
	r0 = r6 >> 8
	r3 = r6 & 0xFF
	r1 = d_device
	r2 = 18
	if (r0 == 1) goto send
	r1 = d_config
	.ifdef CDC
	r2 = d_config_end - d_config
	if (r0 == 2) goto send
	.ifdef CDC_HID                /* COMポートとHIDを組み合わせるとき。使う側が d_report と d_hid を用意する */
	r1 = d_report
	r2 = d_report_end - d_report
	if (r0 == 0x22) goto send
	r1 = d_hid
	r2 = 9
	if (r0 == 0x21) goto send
	.endif
	.else
	r2 = 34
	if (r0 == 2) goto send
	r1 = d_report
	r2 = d_report_end - d_report
	if (r0 == 0x22) goto send
	r1 = d_config + 18
	r2 = 9
	if (r0 == 0x21) goto send
	.endif
	if (r0 != 3) goto stall
	r1 = d_str0
	r2 = d_str1 - d_str0
	if (r3 == 0) goto send
	r1 = d_str1
	r2 = d_str2 - d_str1
	if (r3 == 1) goto send
	r1 = d_str2
	r2 = d_str_end - d_str2
	if (r3 != 2) goto stall

/* r1=番地, r2=長さ, r5=wLength。返事の送信を始める */
send:
	if (r5 == 0) goto ack
	r0 = 0
	if (r2 >= r5) goto 1f         /* 要求より短く、64の倍数なら、最後に空のパケットがいる */
	r0 = 1
	goto 2f
1:	r2 = r5
2:	[r7+V_ZLP] = r0
	[r7+V_PTR] = r1
	[r7+V_LEN] = r2
	r0 = 1
	[r7+V_STATE] = r0
	r1 = 0x40
	call csr0_write
	call tx_next
	{pc, r6-r4} = [sp++]

/* ---- 次の64バイトを送る ---- */
tx_next:
	[--sp] = {rets, r5, r4}
	r0 = CSR0
	call musb_read
	if ((r0 & 2) != 0) goto 9f    /* 前のパケットがまだ残っている */
	r5 = [r7+V_LEN]
	r4 = 64
	if (r5 >= r4) goto 1f
	r4 = r5
1:	r5 = r5 - r4
	[r7+V_LEN] = r5
	r1 = [r7+V_PTR]
	r2 = EP0BUF
	r3 = r4
	if (r3 == 0) goto 3f
2:	r0 = b[r1++=1] (u)
	b[r2++=1] = r0
	r3 += -1
	if (r3 != 0) goto 2b
3:	[r7+V_PTR] = r1
	csync
	r0 = USB
	[r0+8] = r4
	r1 = 2                        /* 続きあり */
	if (r5 != 0) goto 5f
	if (r4 != 64) goto 4f
	r0 = [r7+V_ZLP]
	if (r0 != 0) goto 5f
4:	r0 = 0
	[r7+V_STATE] = r0
	r1 = 0x0A                     /* 最後のパケット */
5:	call csr0_write
9:	{pc, r5, r4} = [sp++]

	.ifdef CDC
	.include "../common/cdc.inc"
	.else
/* ---- SET_REPORTのデータ。書き込み要求なら、書き込みモードへの移行を予約する ---- */
rx_data:
	[--sp] = {rets, r5, r4}
	r0 = COUNT0
	call musb_read
	r1 = 64
	if (r0 != r1) goto 1f
	r1 = EP0BUF
	r2 = [r1+0]
	r3 = 0x46444C4A               /* "JLDF" */
	if (r2 != r3) goto 1f
	r2 = [r1+4]
	r3 = 0xA55A0155               /* "U", 版1, 0x5A, 0xA5 */
	if (r2 != r3) goto 1f
	r0 = 50                       /* PCへの返事が終わるまで待ってから移る */
	[r7+V_DFU] = r0
1:	r0 = 0
	[r7+V_STATE] = r0
	r1 = 0x48
	call csr0_write
	{pc, r5, r4} = [sp++]

/* ---- ディスクリプタ ---- */
	.balign 4
d_device:                             /* VID/PIDは試作用の番号。製品には使わない */
	.byte 18, 1, 0x10, 0x01, 0, 0, 0, 64, 0xFE, 0xCA, 0x04, 0x40, 0x00, 0x01, 1, 2, 0, 1
d_config:
	.byte 9, 2, 34, 0, 1, 1, 0, 0x80, 200
	.byte 9, 4, 0, 0, 1, 3, 0, 0, 0
	.byte 9, 0x21, 0x11, 0x01, 0, 1, 0x22, d_report_end - d_report, 0
	.byte 7, 5, 0x81, 3, 8, 0, 100
d_report:
	.byte 0x06, 0x00, 0xFF, 0x09, 0x01, 0xA1, 0x01, 0x15, 0x00, 0x26, 0xFF, 0x00, 0x75, 0x08
	.byte 0x95, 0x40, 0x09, 0x01, 0xB1, 0x02      /* Feature 64バイト */
	.byte 0x95, 0x08, 0x09, 0x02, 0x81, 0x02      /* Input 8バイト(使わない) */
	.byte 0xC0
d_report_end:
d_str0:
	.byte 4, 3, 0x09, 0x04
d_str1:
	.byte d_str2 - d_str1, 3
	.byte 'v',0, 'o',0, 'i',0, 'c',0, 'e',0, '-',0, 'l',0, 'i',0, 'g',0, 'h',0, 't',0
d_str2:
	.byte d_str_end - d_str2, 3
	.byte 'J',0, 'L',0, 'D',0, 'F',0, 'U',0, ' ',0, 't',0, 'e',0, 's',0, 't',0
d_str_end:
	.endif
	.balign 4
ram_end:
