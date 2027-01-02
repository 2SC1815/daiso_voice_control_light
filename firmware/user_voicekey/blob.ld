/* C言語の部分。コード、重み、変数のすべてをRAMに置く(フラッシュの読み出し待ちをなくすため) */
ENTRY(app)
MEMORY { ram (rwx) : ORIGIN = 0x18000, LENGTH = 0x10000 }
SECTIONS {
  .blob : { KEEP(*(.head)) *(.text*) *(.rodata*) *(.data*) . = ALIGN(4); } > ram
  .bss (NOLOAD) : { __bss_start = .; *(.bss*) *(COMMON) . = ALIGN(4); __bss_end = .; } > ram
}
