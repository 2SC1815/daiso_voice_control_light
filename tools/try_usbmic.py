#!/usr/bin/env python3
"""USBマイク(firmware/user_usbmic)を、Windowsの標準のマイクとして録音して確かめる。ほかのマイクには触れない。
  python tools/try_usbmic.py                        10秒録音し、音の大きさ、周波数、途切れを調べる
  python tools/try_usbmic.py 録音.wav --sec 30      30秒録音し、ファイルにも保存する
  python tools/try_usbmic.py --gain 12              マイクの増幅を変える(0〜14。挿し直すと8に戻る)
  python tools/try_usbmic.py --cmd I                命令を1つ送り、返事を表示する(firmware/user_usbmic/user_usbmic.s の説明を見る)
  python tools/try_usbmic.py --dfu                  書き込みモードへ移す
録音できないときは、Windowsの設定の「プライバシーとセキュリティ」→「マイク」で、デスクトップアプリの使用を許可する。"""
import argparse, array, math, subprocess, sys, tempfile, time, wave
from pathlib import Path
RATE = 16000; ID = (0xCAFE, 0x4006)
# Microsoft Store版のPythonからは録音の窓口を開けなかったので、録音だけPowerShell(Windowsに標準で入っている)で行う
CS = r"""
using System; using System.IO; using System.Text; using System.Threading; using System.Diagnostics; using System.Runtime.InteropServices;
public static class Rec {
  [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode, Pack = 1)] struct Caps { public short a, b; public int v; [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 32)] public string name; public int f; public short c, r; }
  [StructLayout(LayoutKind.Sequential)] struct Hdr { public IntPtr data; public int len, rec; public IntPtr user; public int flags, loops; public IntPtr next, res; }
  [DllImport("winmm")] static extern int waveInGetNumDevs();
  [DllImport("winmm", CharSet = CharSet.Unicode)] static extern int waveInGetDevCapsW(IntPtr i, out Caps c, int n);
  [DllImport("winmm", CharSet = CharSet.Unicode)] static extern int waveInGetErrorTextW(int e, StringBuilder b, int n);
  [DllImport("winmm")] static extern int waveInOpen(out IntPtr h, int id, short[] f, IntPtr cb, IntPtr u, int fl);
  [DllImport("winmm")] static extern int waveInPrepareHeader(IntPtr h, IntPtr x, int n);
  [DllImport("winmm")] static extern int waveInUnprepareHeader(IntPtr h, IntPtr x, int n);
  [DllImport("winmm")] static extern int waveInAddBuffer(IntPtr h, IntPtr x, int n);
  [DllImport("winmm")] static extern int waveInStart(IntPtr h);
  [DllImport("winmm")] static extern int waveInReset(IntPtr h);
  [DllImport("winmm")] static extern int waveInClose(IntPtr h);
  static void Ck(int e, string s) { if (e != 0) { var b = new StringBuilder(256); waveInGetErrorTextW(e, b, 256); throw new Exception(s + ": " + b); } }
  public static string Names() { var s = new StringBuilder(); for (int i = 0; i < waveInGetNumDevs(); i++) { Caps c; waveInGetDevCapsW((IntPtr)i, out c, 80); s.Append(c.name + "\n"); } return s.ToString(); }
  public static string Run(int dev, double sec, string path) {
    IntPtr h; int size = 3200, n = Marshal.SizeOf(typeof(Hdr)), k = 0; double first = 0, last = 0; long total = (long)(sec * 32000), got = 0;
    Ck(waveInOpen(out h, dev, new short[] { 1, 1, 16000, 0, 32000, 0, 2, 16, 0 }, IntPtr.Zero, IntPtr.Zero, 0), "open");
    var xs = new IntPtr[8]; var w = Stopwatch.StartNew(); var buf = new byte[size];
    try { using (var o = File.Create(path)) {
      for (int i = 0; i < 8; i++) { xs[i] = Marshal.AllocHGlobal(n); Marshal.StructureToPtr(new Hdr { data = Marshal.AllocHGlobal(size), len = size }, xs[i], false); Ck(waveInPrepareHeader(h, xs[i], n), "prepare"); Ck(waveInAddBuffer(h, xs[i], n), "add"); }
      Ck(waveInStart(h), "start");
      while (got < total) {
        var x = (Hdr)Marshal.PtrToStructure(xs[k % 8], typeof(Hdr));
        if ((x.flags & 1) != 0) { last = w.Elapsed.TotalSeconds; if (k == 0) first = last; Marshal.Copy(x.data, buf, 0, x.rec); o.Write(buf, 0, x.rec); got += x.rec; Ck(waveInAddBuffer(h, xs[k % 8], n), "add"); k++; }
        else if (w.Elapsed.TotalSeconds - last > 3) throw new Exception("no sound for 3 seconds"); else Thread.Sleep(5); } }
    } finally { waveInReset(h); foreach (var x in xs) if (x != IntPtr.Zero) waveInUnprepareHeader(h, x, n); waveInClose(h); }
    return k > 1 ? ((k - 1) * size / 2 / (last - first)).ToString(System.Globalization.CultureInfo.InvariantCulture) : "0"; } }
"""
def ps(call, d):
    f = Path(d) / 'rec.ps1'; f.write_text(f"$ErrorActionPreference='Stop'\n[Console]::OutputEncoding=[Text.Encoding]::UTF8\nAdd-Type -TypeDefinition @'\n{CS}\n'@\n{call}\n", encoding='utf-8-sig')
    p = subprocess.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(f)], capture_output=True, text=True, encoding='utf-8', errors='replace')
    if p.returncode: sys.exit('録音できませんでした: ' + next((x for x in p.stderr.splitlines() if x.strip()), '?'))
    return p.stdout.strip()
def names():
    with tempfile.TemporaryDirectory() as d: return ps('[Rec]::Names()', d).splitlines()
def record(dev, sec):
    with tempfile.TemporaryDirectory() as d: o = Path(d) / 'a.raw'; r = ps(f"[Rec]::Run({dev}, {sec}, '{o}')", d); return o.read_bytes(), float(r)
def db(p): return 10 * math.log10(p / 32768 ** 2) if p > 0 else -120.
def port(sec=5):
    from serial.tools import list_ports; end = time.monotonic() + sec
    while True:
        p = [x.device for x in list_ports.comports() if (x.vid, x.pid) == ID and x.device]
        if len(p) > 1: sys.exit(f'USBマイクが2つ以上あります: {p}')
        if p: return p[0]
        if time.monotonic() > end: sys.exit('USBマイクのCOMポートが見つかりません')
        time.sleep(.2)
def command(line):
    import serial
    with serial.Serial(port(), 115200, timeout=1, write_timeout=1) as s: s.reset_input_buffer(); s.write(line.encode() + b'\n'); return s.readline().decode('ascii', 'replace').strip() or '返事がありません'
def dfu():
    import serial; from serial.tools import list_ports; p = port()
    try: serial.Serial(p, 1200).close()
    except serial.SerialException as e: print('閉じる前に切れました(異常ではありません):', e)
    end = time.monotonic() + 5
    while any(x.device == p for x in list_ports.comports()):
        if time.monotonic() > end: sys.exit('不合格: 移りません')
        time.sleep(.1)
    print('COMポートが消えました。書き込みモードへ移っています')
def look(d):
    """音の大きさ、値の範囲、途切れ(同じ値が5ms以上続く所)を調べる"""
    a = array.array('h', d); n = len(a); m = sum(a) / n; runs = []; s = 0
    for i in range(1, n + 1):
        if i == n or a[i] != a[s]:
            if i - s >= RATE // 200: runs.append((s / RATE, (i - s) * 1000 / RATE))
            s = i
    return dict(lo=min(a), hi=max(a), mean=m, db=db(sum((v - m) ** 2 for v in a) / n), clip=sum(abs(v) >= 32767 for v in a), runs=runs)
def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); p.add_argument('wav', nargs='?'); p.add_argument('--sec', type=float, default=10); p.add_argument('--gain', type=int, choices=range(15), metavar='0-14'); p.add_argument('--cmd'); p.add_argument('--dfu', action='store_true'); a = p.parse_args()
    if a.dfu: return dfu()
    if a.cmd or a.gain is not None: r = command(a.cmd or f'G{a.gain}'); print(r); return not r.startswith(('NG', '返事'))
    n = names()
    i = [k for k, x in enumerate(n) if 'USB mic' in x]
    if len(i) != 1: sys.exit(f'「USB mic」が1つだけ必要ですが、{len(i)}つ見つかりました: {n}')
    d, rate = record(i[0], a.sec); r = look(d); print(f'{n[i[0]]}: {len(d) / 2 / RATE:.1f}秒、{rate:.0f}Hz(PCの時計)'); print(f'値 {r["lo"]}〜{r["hi"]}、平均 {r["mean"]:.0f}、音の大きさ {r["db"]:.1f}dBFS、振り切れた値 {r["clip"]}個')
    mid = [x for x in r['runs'] if x[0] > .5]; print(f'途切れ(5ms以上同じ値): 最初の0.5秒より後に{len(mid)}回', ' '.join(f'{t:.2f}秒から{l:.0f}ms' for t, l in mid[:5]))
    if a.wav:
        with wave.open(a.wav, 'wb') as o: o.setnchannels(1); o.setsampwidth(2); o.setframerate(RATE); o.writeframes(d)
        print('保存しました:', a.wav)
    if r['lo'] == r['hi']: print('注意: 値がまったく変わりません'); return False
    print('不合格' if mid else '合格'); return not mid
if __name__ == '__main__': sys.exit(main() is False)
