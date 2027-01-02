#!/usr/bin/env python3
"""音声で操作するメディアキー(firmware/user_voicekey)がCOMポートに出す文を表示し、時刻を付けて記録する。Ctrl+Cで終わる。
  python tools/try_voicekey.py                 表示を続ける。記録は recordings/log/ に保存する
  python tools/try_voicekey.py --quiet         聞き取った結果だけを出す
  python tools/try_voicekey.py --all           40msごとの確率も出す
  python tools/try_voicekey.py --cmd "T60 60"  先に命令を送る(何度でも指定できる。命令は firmware/user_voicekey/app.c の先頭)
  python tools/try_voicekey.py --sec 30        30秒で終わる
  python tools/try_voicekey.py --dfu           1200bpsで開いて、書き込みモードへ移す"""
import argparse, sys, time
from datetime import datetime
from pathlib import Path
import serial
from serial.tools import list_ports
IDS = [(0xCAFE, 0x4008)]; root = Path(__file__).resolve().parent.parent
def port(sec=20):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        p = [x.device for x in list_ports.comports() if (x.vid, x.pid) in IDS and x.device]
        if len(p) > 1: sys.exit(f'同じ番号のCOMポートが2つ以上あります: {p}')
        if p: return p[0]
        time.sleep(.2)
    sys.exit('「voice keys」のライトが見つかりません')
if __name__ == '__main__':
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument('--quiet', action='store_true'); a.add_argument('--all', action='store_true'); a.add_argument('--cmd', action='append', default=[]); a.add_argument('--sec', type=float); a.add_argument('--dfu', action='store_true'); a = a.parse_args(); p = port()
    if a.dfu:
        try: serial.Serial(p, 1200).close()
        except serial.SerialException as e: print('閉じる前に切れました(異常ではありません):', e)
        end = time.monotonic() + 5
        while any(x.device == p for x in list_ports.comports()):
            if time.monotonic() > end: sys.exit('不合格: 移りません')
            time.sleep(.1)
        print('COMポートが消えました。書き込みモードへ移っています'); sys.exit()
    d = root / 'recordings/log'; d.mkdir(parents=True, exist_ok=True); f = d / f'{datetime.now():%Y%m%d_%H%M%S}.txt'; print(p, '記録:', f)
    try:
        with serial.Serial(p, 115200, timeout=.2, write_timeout=1) as s, f.open('w', encoding='utf-8') as out:
            for c in [f'D{0 if a.quiet else 2 if a.all else 1}', *a.cmd]: s.write(c.encode() + b'\n'); time.sleep(.1)
            end = time.monotonic() + a.sec if a.sec else None; b = b''
            while end is None or time.monotonic() < end:
                b += s.read(s.in_waiting or 1); *l, b = b.split(b'\n')
                for x in l: t = f'{datetime.now():%H:%M:%S.%f}'[:-3] + ' ' + x.decode('ascii', 'replace').rstrip(); print(t, flush=True); out.write(t + '\n'); out.flush()
    except KeyboardInterrupt: pass
    except serial.SerialException as e: sys.exit(f'COMポートが切れました: {e}')
