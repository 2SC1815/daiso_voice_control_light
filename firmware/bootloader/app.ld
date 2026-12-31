ENTRY(_start)
/* 1セクタ(0x01000)に収まる上限は 0x2000 - 0x1220 = 0xDE0 バイト。
   .ram は build.py が .text の直後につなげ、起動時に 0x12000 へコピーして実行する。 */
MEMORY { flash (rx) : ORIGIN = 0x1E00120, LENGTH = 0x100
         ram  (rwx) : ORIGIN = 0x12000,   LENGTH = 0xCE0 }
SECTIONS {
  .text : { *(.text*) . = ALIGN(4); } > flash
  .ram  : { *(.ram*)  . = ALIGN(4); } > ram
  __ram_load = ADDR(.text) + SIZEOF(.text);
}
