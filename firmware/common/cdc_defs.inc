/* 仮想COMポートで使う番地と変数 */
	.equ CDC, 1
	.ifndef CDC_PID
	.equ CDC_PID, 0x4001
	.endif
	.equ RXMAXP, 0x13
	.equ RXCSRL, 0x14
	.equ RXCSRH, 0x15
	.equ V_LINE, 0x100            /* 通信速度など7バイト */
	.equ V_RPTR, 0x108            /* 送る返事の番地 */
	.equ V_RLEN, 0x10C            /* 送る返事の長さ。0=なし */
	.equ CDC_RXBUF, 0x13140
	.equ CDC_NOTIFY, 0x13180

	.macro CDC_REQUESTS
	.ifdef CDC_COMPOSITE          /* ほかの機能と組み合わせるとき。使う側の MORE_REQUESTS を先に調べる */
	MORE_REQUESTS
	.endif
	r1 = 0x2021                   /* SET_LINE_CODING */
	if (r0 == r1) goto set_line
	r1 = 0x21A1                   /* GET_LINE_CODING */
	if (r0 == r1) goto get_line
	r1 = 0x2221                   /* SET_CONTROL_LINE_STATE (DTR/RTS) */
	.ifdef CDC_LINE_STATE
	if (r0 == r1) goto line_state /* 使う側で処理する。r6のbit 0がDTR。終わりに goto ack */
	.else
	if (r0 == r1) goto ack
	.endif
	r1 = 0x2321                   /* SEND_BREAK */
	if (r0 == r1) goto ack
	r1 = 0x0102
	if (r0 == r1) goto clear_halt
	.endm
