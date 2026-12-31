#!/usr/bin/env python3
"""COMポートのライト(firmware/user_com)を確かめる。
  python tools/try_com.py            Aで点灯、Bで消灯を3回ずつ。返事も確かめる(目で見る用に1秒おき)
  python tools/try_com.py --sec 30   続けて速くやりとりし、誤りと返事の時間を測る
  python tools/try_com.py --dfu      1200bpsで開いて、書き込みモードへ移す"""
import argparse, sys, time
import serial
from serial.tools import list_ports
ID = (0xCAFE, 0x4001); ANS = {b'A': b'ON\r\n', b'B': b'OFF\r\n'}
def port(sec=20):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        p = [x.device for x in list_ports.comports() if (x.vid, x.pid) == ID and x.device]      # 現れた直後は、名前がまだ空のことがある
        if len(p) > 1: sys.exit(f'同じ番号のCOMポートが2つ以上あります: {p}')
        if p: return p[0]
        time.sleep(.2)
    sys.exit('COMポートのライトが見つかりません')
def ask(s, c): t = time.perf_counter(); s.write(c); r = s.read(len(ANS[c])); return r == ANS[c], (time.perf_counter() - t) * 1000, r
if __name__ == '__main__':
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument('--sec', type=float); a.add_argument('--dfu', action='store_true'); a = a.parse_args(); p = port(); print(p)
    if a.dfu:
        try: serial.Serial(p, 1200).close()
        except serial.SerialException as e: print('閉じる前に切れました(異常ではありません):', e)
        end = time.monotonic() + 5
        while any(x.device == p for x in list_ports.comports()):
            if time.monotonic() > end: sys.exit('不合格: 移りません')
            time.sleep(.1)
        print('COMポートが消えました。書き込みモードへ移っています'); sys.exit()
    bad = 0; ms = []
    with serial.Serial(p, 115200, timeout=1, write_timeout=1) as s:
        s.reset_input_buffer(); end = time.monotonic() + (a.sec or 0); k = 0
        while time.monotonic() < end if a.sec else k < 6:
            c = b'AB'[k & 1:][:1]; ok, t, r = ask(s, c); k += 1; bad += not ok; ms.append(t)
            if not ok: s.reset_input_buffer()
            if not a.sec: print(c.decode(), '→', r, f'{t:.1f}ms'); time.sleep(1)
    ms.sort(); print(f'{k}回、誤り{bad}回。返事まで 中央{ms[k // 2]:.1f}ms、最大{ms[-1]:.1f}ms'); print('不合格' if bad else '合格'); sys.exit(bad > 0)
