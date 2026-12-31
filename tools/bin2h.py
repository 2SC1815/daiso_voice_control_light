#!/usr/bin/env python3
"""code.bin を、Picoのプログラムに埋め込む配列(32ビット、リトルエンディアン)にする。
使い方: python tools/bin2h.py firmware/isp_dfu/build/code.bin pico/jlisp/isp_dfu.h --crc     --crc は末尾にCRC16を1語付ける(isp_dfu用)"""
import struct, sys
from pathlib import Path
src, dst = map(Path, sys.argv[1:3]); b = src.read_bytes(); b += bytes(-len(b) % 4)
if '--crc' in sys.argv: sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'refs/jl-uboot-tool')); from jltech.crc import jl_crc16; b += struct.pack('<I', jl_crc16(b))
w = struct.unpack(f'<{len(b) // 4}I', b)
dst.write_text(f'// {src.as_posix()} から tools/bin2h.py で作成。手で直さない\nstatic const uint32_t {dst.stem}[] = {{\n' + ''.join('    ' + ' '.join(f'0x{x:08X},' for x in w[i:i + 6]) + '\n' for i in range(0, len(w), 6)) + '};\n', encoding='utf-8', newline='\n'); print(dst, len(w), '語')
