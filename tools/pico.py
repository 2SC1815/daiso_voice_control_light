"""Pico(RP2040)のシリアルと、書き込み用ドライブを探す。light.py が使う"""
import sys, threading, time
from pathlib import Path
import serial, serial.tools.list_ports as L
def port(wait=0):
    end = time.monotonic() + wait
    while True:
        p = [x.device for x in L.comports() if x.vid == 0x2E8A]
        if len(p) == 1: return p[0]
        if len(p) > 1 or time.monotonic() > end: sys.exit(f'Picoのシリアルが{len(p)}個見つかりました。1個だけつないでください')
        time.sleep(.2)
def bootsel():
    """RP2040の書き込み用ドライブを、中のファイルで見分ける(ライトのドライブと取り違えないため)"""
    import ctypes, string
    hit = []
    def look(x):                                      # 応答しないドライブで固まらないよう、別スレッドで調べる
        try:
            if 'RPI-RP2' in Path(x + ':/INFO_UF2.TXT').read_text(): hit.append(Path(x + ':/'))
        except OSError: pass
    for x in string.ascii_uppercase[3:]:
        if ctypes.windll.kernel32.GetDriveTypeW(x + ':\\') == 2: threading.Thread(target=look, args=(x,), daemon=True).start()
    end = time.monotonic() + 1.5
    while not hit and time.monotonic() < end: time.sleep(.05)
    return hit[0] if hit else None
