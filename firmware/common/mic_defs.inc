/* マイクで使う番地。使う側は N(1回に受け取る個数)、ADC_BUF(N×2個の輪)、GAIN(増幅の最初の設定)を先に決める */
	.equ AUDIO, 0x1E2F00          /* +0x40 ADC_CON +44 ADR +48 LEN +4C PNS +50 HWP +54 SRP +58 SRN */
	.equ DAA_CON0, 0x1E19C0
	.equ DAA_CON1, 0x1E19C4
	.equ DAA_CON2, 0x1E19C8
	.equ DAA_CON3, 0x1E19CC
	.equ ADA_CON0, 0x1E19E0
	.equ ADA_CON1, 0x1E19E4
	.equ ADA_CON2, 0x1E19E8
	.equ PORTA, 0x1E5000          /* +8 向き +C デジタル入力 +10 プルアップ +14 プルダウン */
