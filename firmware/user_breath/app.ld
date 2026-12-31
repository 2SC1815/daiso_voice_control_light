ENTRY(_start)
/* ユーザープログラム。フラッシュ0x02000のヘッダ32バイトの直後(0x02020)から始まる */
MEMORY { flash (rx) : ORIGIN = 0x1E00F20, LENGTH = 0x7BFE0 }
SECTIONS { .text : { *(.text*) *(.rodata*) } > flash }
