ENTRY(_start)
/* .ram は 0x12000、C言語の部分(.data)は 0x18000 へ、起動時に写す。フラッシュでは .text、.ram、.data の順に並ぶ(build.py) */
MEMORY { flash (rx) : ORIGIN = 0x1E00F20, LENGTH = 0x200
         ram  (rwx) : ORIGIN = 0x12000,   LENGTH = 0x1000
         blob (rwx) : ORIGIN = 0x18000,   LENGTH = 0x10000 }
SECTIONS {
  .text : { *(.text*) . = ALIGN(4); } > flash
  .ram  : { *(.ram*)  . = ALIGN(4); } > ram
  .data : { *(.data*) . = ALIGN(4); } > blob
  __ram_load = ADDR(.text) + SIZEOF(.text);
  __blob_load = __ram_load + SIZEOF(.ram);
}
