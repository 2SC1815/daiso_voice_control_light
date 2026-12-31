ENTRY(_start)
/* ユーザープログラム。フラッシュ0x02020から始まる。.ram は build.py が .text の直後につなげ、起動時に 0x12000 へ写して実行する */
MEMORY { flash (rx) : ORIGIN = 0x1E00F20, LENGTH = 0x100
         ram  (rwx) : ORIGIN = 0x12000,   LENGTH = 0x1000 }
SECTIONS {
  .text : { *(.text*) . = ALIGN(4); } > flash
  .ram  : { *(.ram*)  . = ALIGN(4); } > ram
  __ram_load = ADDR(.text) + SIZEOF(.text);
}
