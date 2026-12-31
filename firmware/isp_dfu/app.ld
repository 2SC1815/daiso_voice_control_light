ENTRY(_start)
/* RP2040がISPで0x10000へ送る。.ram は build.py が .text の直後につなげ、起動後に 0x12000 へ写して実行する */
MEMORY { load (rx)  : ORIGIN = 0x10000, LENGTH = 0x180
         ram  (rwx) : ORIGIN = 0x12000, LENGTH = 0xCE0 }
SECTIONS {
  .text : { *(.text*) . = ALIGN(4); } > load
  .ram  : { *(.ram*)  . = ALIGN(4); } > ram
  __ram_load = ADDR(.text) + SIZEOF(.text);
}
