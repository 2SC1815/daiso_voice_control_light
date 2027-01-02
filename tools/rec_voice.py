#!/usr/bin/env python3
"""音声認識の学習に使う声と、周りの音を、USBマイク(firmware/user_usbmic)で録音する。Windowsの音声効果を通らない方法(排他モード)を使う。
  python tools/rec_voice.py words               画面に出る言葉(voice/words.txt の wake と cmd)を読む。20回ずつ。途中でやめても、次は続きから始まる
  python tools/rec_voice.py words --takes 5     5回ずつにする。後で回数を増やせば、足りない分だけを録る
  python tools/rec_voice.py words --who b       2人目の声。a、b、cのような記号で分ける
  python tools/rec_voice.py words --words voice/my_words.txt    言葉の設定を変える。録音済みの言葉は録り直さない
  python tools/rec_voice.py back tv --min 30    テレビなどの周りの音を30分録る。Ctrl+C で早く終えられる。talk(会話)、quiet(静かな部屋)なども名前にできる
  python tools/rec_voice.py list                集まった数を表示する
保存先は recordings/。どこにも送信しない。録音中は、ほかのソフトからこのマイクを使えない。"""
import argparse, array, ctypes, json, math, random, subprocess, sys, tempfile, threading, time, wave
from pathlib import Path
root = Path(__file__).resolve().parent.parent; OUT = root / 'recordings'; RATE, HOP = 16000, 320
sys.path.insert(0, str(root / 'voice')); import words
WORDS, LABEL = [], []
def setting(path=None): w = words.load(path or words.FILE); WORDS[:], LABEL[:] = w.spoken, w.label
setting()
STYLE = ['ふつうの声で', 'ふつうの声で', '少し早口で', 'ふつうの声で', '小さめの声で', 'ふつうの声で', '少し離れて', 'ふつうの声で', 'ゆっくりと', 'ふつうの声で']
CS = r"""
using System; using System.IO; using System.Runtime.InteropServices;
[ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class MMDeviceEnumerator {}
[ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)] interface IEnumerator { int a(); int b(); [PreserveSig] int GetDevice([MarshalAs(UnmanagedType.LPWStr)] string id, out IDevice d); }
[ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)] interface IDevice { [PreserveSig] int Activate(ref Guid iid, int ctx, IntPtr p, [MarshalAs(UnmanagedType.IUnknown)] out object o); }
[ComImport, Guid("1CB9AD4C-DBFA-4C32-B178-C2F568A703B2"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)] interface IClient {
  [PreserveSig] int Initialize(int mode, int flags, long dur, long per, IntPtr fmt, IntPtr g); int c0(); int c1(); int c2(); int c3(); int c4(); int c5(); [PreserveSig] int Start(); [PreserveSig] int Stop(); int c6(); int c7(); [PreserveSig] int GetService(ref Guid g, [MarshalAs(UnmanagedType.IUnknown)] out object o); }
[ComImport, Guid("C8ADBD64-E71E-48a0-A4DE-185C395CD317"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)] interface ICapture { [PreserveSig] int GetBuffer(out IntPtr p, out uint n, out int fl, out long pos, out long q); [PreserveSig] int ReleaseBuffer(uint n); [PreserveSig] int Next(out uint n); }
public static class Rec {
  static void Ck(int h, string s) { if (h < 0) throw new Exception(s + " " + h.ToString("X8")); }
  public static void Run(string id) {                    // 標準出力へ、16kHz、16ビット、モノラルの音をそのまま流す。受け取る側が閉じたら終わる
    var e = (IEnumerator)(object)new MMDeviceEnumerator(); IDevice d; Ck(e.GetDevice(id, out d), "GetDevice"); var g = typeof(IClient).GUID; object o; Ck(d.Activate(ref g, 23, IntPtr.Zero, out o), "Activate"); var c = (IClient)o;
    var f = Marshal.AllocCoTaskMem(18); Marshal.Copy(new short[] { 1, 1, 16000, 0, 32000, 0, 2, 16, 0 }, 0, f, 9); Ck(c.Initialize(1, 0, 1000000, 1000000, f, IntPtr.Zero), "Initialize"); g = typeof(ICapture).GUID; Ck(c.GetService(ref g, out o), "GetService");
    var r = (ICapture)o; var s = Console.OpenStandardOutput(); int first = 1; var idle = System.Diagnostics.Stopwatch.StartNew(); Ck(c.Start(), "Start");
    try { while (true) { IntPtr p; uint n; int fl; long pos, q; int h = r.GetBuffer(out p, out n, out fl, out pos, out q); Ck(h, "GetBuffer");
      if (h == 0) { var b = new byte[n * 2]; Marshal.Copy(p, b, 0, b.Length); r.ReleaseBuffer(n); if (first == 0 && (fl & 1) != 0) Console.Error.WriteLine("GAP"); first = 0; idle.Restart(); s.Write(b, 0, b.Length); s.Flush(); }
      else { if (idle.ElapsedMilliseconds > 3000) throw new Exception("no sound"); System.Threading.Thread.Sleep(5); } } }
    catch (IOException) {} finally { c.Stop(); } } }
"""
PS = "$ErrorActionPreference='Stop'\ntry {\n$id = @(Get-PnpDevice -PresentOnly -Class AudioEndpoint -ErrorAction SilentlyContinue | Where-Object FriendlyName -match 'USB mic')\nif ($id.Count -ne 1) { throw \"USB mic: $($id.Count)\" }\nAdd-Type -TypeDefinition @'\n" + CS + "\n'@\n[Rec]::Run(($id[0].InstanceId -replace '^SWD\\\\MMDEVAPI\\\\','').ToLower())\n} catch { [Console]::Error.WriteLine('ERR ' + $_.Exception.Message); exit 1 }\n"
class Store:
    """届いた音と、20msごとの大きさ(dBFS)をためる"""
    def __init__(s): s.a = array.array('h'); s.lv = []; s.gap = 0; s.err = ''
    def feed(s, d):
        s.a.frombytes(d)
        while (len(s.lv) + 1) * HOP <= len(s.a): f = s.a[len(s.lv) * HOP:(len(s.lv) + 1) * HOP]; m = sum(f) / HOP; s.lv.append(10 * math.log10((sum(v * v for v in f) / HOP - m * m + .1) / 32768 ** 2))
class Mic(Store):
    def __init__(s):
        super().__init__(); s.dir = tempfile.TemporaryDirectory(); f = Path(s.dir.name) / 'rec.ps1'; f.write_text(PS, encoding='utf-8-sig')
        s.p = subprocess.Popen(['powershell', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', str(f)], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=0x08000000)
        for t in (s._out, s._err): threading.Thread(target=t, daemon=True).start()
    def _out(s):
        r = b''
        try:
            while d := s.p.stdout.read1(65536): r += d; n = len(r) & ~1; s.feed(r[:n]); r = r[n:]
        except (ValueError, OSError): return                      # close() で閉じた
        s.p.wait(); time.sleep(.2); s.err = s.err or '録音が止まりました'
    def _err(s):
        for l in s.p.stderr:
            l = l.decode('utf-8', 'replace').strip()
            if l == 'GAP': s.gap += 1
            elif l.startswith('ERR'): s.err = {'8889000A': 'ほかのソフトがこのマイクを使っています', '80070005': 'マイクの使用が許可されていません。Windowsの設定の「プライバシーとセキュリティ」→「マイク」を確認してください'}.get(l[-8:], 'USBマイクが見つからないか、録音できません') + f' ({l[4:]})'
    def wait(s, sec=25):
        end = time.monotonic() + sec
        while not s.a:
            if s.err or time.monotonic() > end: sys.exit(s.err or '音が届きません')
            time.sleep(.05)
    def close(s):
        s.p.kill() if s.p.poll() is None and not s.a else None      # 音が流れていれば、読み口を閉じると自分で終わる
        try: s.p.stdout.close()
        except (OSError, ValueError): pass
        try: s.p.wait(3)
        except subprocess.TimeoutExpired: s.p.kill()
        time.sleep(.1); s.dir.cleanup()
def save(p, a, rate=RATE):
    p.parent.mkdir(parents=True, exist_ok=True); t = p.with_suffix('.tmp')
    with wave.open(str(t), 'wb') as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(a.tobytes())
    t.replace(p)
def voice(lv, noise):
    """大きさの列から、声の始まりと終わり(20ms単位)を探す。(始まり, 終わり, 一番大きい所) か None"""
    th = max(noise + 10, -62); on = [i for i, v in enumerate(lv) if v > th]; best = None; run = []
    for i in on + [10 ** 9]:
        if run and i - run[-1] > 18:                               # 0.36秒以上空いたら別の音とみなす
            if len(run) >= 8: q = (run[0], run[-1] + 1, max(lv[run[0]:run[-1] + 1])); best = q if best is None or q[2] > best[2] else best
            run = []
        run.append(i)
    return best
def files(d):
    """録音済みのもの。[(言葉の番号, 何回目, ファイル)]。番号は今の言葉の設定のもので、記録(log.jsonl)の言葉から決める"""
    f = d / 'log.jsonl'; q = {j['file']: j['word'] for j in map(json.loads, f.open(encoding='utf-8'))} if f.exists() else {}
    return [(WORDS.index(w), int(Path(n).stem.rsplit('_', 1)[1]), d / n) for n, w in q.items() if w in WORDS and (d / n).exists()]
class Session:
    """言葉の収録の進行。画面とは分けてあるので、模擬の音でも試せる。show = (大きな文字, 説明, 色)"""
    LEN, END, GAP = 3.2, .6, .45                                   # 1語の最大の長さ、声の後に待つ時間、次の言葉までの間(秒)
    def __init__(s, src, who, takes, seed=None):
        s.src, s.dir, s.takes, s.g = src, OUT / who, takes, random.Random(seed); s.bad = s.saved = 0; s.last = None; s.hist = []; s.queue = []; s.block = None; s.state = 'ready'; s.note = ''; s.next_block()
    def have(s): return {(w, t) for w, t, _ in files(s.dir)}
    def left(s): h = s.have(); return sum((w, t) not in h for w in range(len(WORDS)) for t in range(s.takes))
    def next_block(s):
        h = s.have()
        for t in range(s.takes):
            q = [(w, t) for w in range(len(WORDS)) if (w, t) not in h]
            if q:
                s.g.shuffle(q)
                if len(q) > 1 and q[0][0] == s.last: q.append(q.pop(0))     # 同じ言葉を続けて出さない
                s.queue, s.block, s.state = q, t, 'ready'; s.show = (STYLE[t % len(STYLE)], 'スペースキーで始めます', 'style'); return
        s.state = 'done'; s.show = ('終わりました', f'{len(WORDS)}語を{s.takes}回ずつ録りました。ウィンドウを閉じてください', 'style')
    def key(s, k):
        if k == 'space':
            if s.state in ('ready', 'pause'): s.state = 'gap'; s.t = len(s.src.a); s.show = ('', '', 'word')
            elif s.state in ('gap', 'rec'): s.state = 'pause'; s.show = ('休憩中', 'スペースキーで続けます', 'style')
        if k == 'undo' and s.hist and s.state != 'rec':             # 直前の1つを消して録り直す
            f, it = s.hist.pop(); f.unlink(missing_ok=True); s.saved -= 1; s.note = f'「{WORDS[it[0]]}」を録り直します'
            if s.block != it[1]: s.queue, s.block = [], it[1]
            s.queue.insert(0, it); s.state = 'ready'; s.show = (STYLE[it[1] % len(STYLE)], 'スペースキーで続けます', 'style')
    def tick(s):
        n = len(s.src.a)
        if s.state == 'gap' and n - s.t >= s.GAP * RATE:
            if not s.queue: return s.next_block()
            s.item = s.queue.pop(0); s.last = s.item[0]; s.state = 'rec'; s.t = n; s.show = (WORDS[s.item[0]], STYLE[s.item[1] % len(STYLE)], 'word')
        elif s.state == 'pause' and getattr(s, 'item', None): s.queue.insert(0, s.item) if s.item not in s.queue and s.item not in s.have() else None; s.item = None
        elif s.state == 'rec':
            i, lv = s.t // HOP, s.src.lv; old = sorted(lv[max(0, i - 75):i]); noise = old[len(old) // 4] if old else -60; v = voice(lv[i:], noise); now = len(lv) - i
            if (v and now - v[1] > s.END * 50) or now > s.LEN * 50: s.finish(v, noise, now)
    def finish(s, v, noise, now):
        w, t = s.item; a = s.src.a[max(0, s.t - RATE // 4):(s.t // HOP + now) * HOP]; why = ''
        if noise > -45: why = '周りの音が大きすぎます。テレビなどを消してください'
        elif not v: why = '声が聞き取れませんでした'
        elif max(map(abs, a)) >= 32700: why = '音が大きすぎて振り切れました。少し離れてください'
        elif v[2] - noise < 15: why = '周りの音に比べて声が小さすぎます'
        elif v[0] < 3: why = '言葉が出る前に声が始まりました'
        elif now - v[1] <= 5: why = '言葉の終わりが切れました'
        s.item = None; s.state = 'gap'; s.t = len(s.src.a)
        if why: s.bad += 1; s.note = f'{why}。「{WORDS[w]}」は後でもう一度出します'; s.queue.append((w, t)); s.show = ('', why, 'bad'); s.t += RATE // 2; return
        f = s.dir / f'{LABEL[w]}_{t:02d}.wav'; save(f, a); s.hist.append((f, (w, t))); s.saved += 1; s.note = ''; s.show = ('', '録れました', 'word')
        with open(s.dir / 'log.jsonl', 'a', encoding='utf-8') as o: o.write(json.dumps(dict(file=f.name, word=WORDS[w], style=STYLE[t % len(STYLE)], time=time.strftime('%Y-%m-%d %H:%M:%S'), noise=round(noise, 1), peak=round(v[2], 1), start=round(v[0] * .02 + .25, 2), end=round(v[1] * .02 + .25, 2)), ensure_ascii=False) + '\n')
def window(s, auto=0):
    import tkinter as tk
    if sys.platform == 'win32':
        try: ctypes.windll.shcore.SetProcessDpiAwareness(1)        # 文字をにじませない
        except OSError: pass
    r = tk.Tk(); z = r.winfo_fpixels('1i') / 96; px = lambda v: int(v * z); r.title('声の収録'); r.geometry(f'{px(900)}x{px(560)}'); r.configure(bg='white'); r.attributes('-topmost', True); r.after(800, lambda: r.attributes('-topmost', False)); r.focus_force()
    L = lambda size, fg='#444', **k: tk.Label(r, font=('Yu Gothic UI', -px(size)), bg='white', fg=fg, **k)
    top = L(22); top.pack(side='top', pady=(px(16), 0)); L(16, '#777', text='スペース: 開始と休憩    BackSpace: 直前を録り直す    Esc: 終わる（続きは次回）').pack(side='bottom', pady=(px(4), px(16)))      # 下から順に場所を取る
    note = L(18, '#a33', wraplength=px(860)); note.pack(side='bottom'); bar = tk.Canvas(r, width=px(600), height=px(18), bg='#eee', highlightthickness=0); bar.pack(side='bottom', pady=px(16)); box = bar.create_rectangle(0, 0, 0, px(18), fill='#3a7', width=0); sub = L(26); sub.pack(side='bottom'); big = L(88); big.pack(expand=True)
    r.bind('<space>', lambda e: s.key('space')); r.bind('<BackSpace>', lambda e: s.key('undo')); r.bind('<Escape>', lambda e: r.destroy()); total = len(WORDS) * s.takes; base = total - s.left(); done = [0]
    def loop():
        if s.src.err: big['text'] = ''; sub.config(text=s.src.err, fg='#a33'); return
        s.tick(); big.config(text=s.show[0], fg='#06c' if s.show[2] == 'style' else '#111'); sub.config(text=s.show[1], fg='#a33' if s.show[2] == 'bad' else '#444'); top['text'] = f'{base + s.saved} / {total}'; note['text'] = s.note
        bar.coords(box, 0, 0, px(max(0, min(600, (s.src.lv[-1] + 80) * 8))) if s.src.lv else 0, px(18)); r.after(30, loop)
    loop()
    if auto: r.after(int(auto * 1000), r.destroy)
    r.mainloop()
def awake(on):
    if sys.platform == 'win32': ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if on else 0x80000000)     # 録音中はスリープさせない
def back(name, minutes, src):
    d = OUT / 'back'; k = len(list(d.glob(f'{name}_*.wav'))); pos = 0; n = 60 * RATE; end = int(minutes * n); t = time.strftime('%Y%m%d_%H%M%S')
    def put(b): nonlocal k; f = d / f'{name}_{t}_{k:03d}.wav'; save(f, src.a[:b]); del src.a[:b]; del src.lv[:b // HOP]; k += 1
    try:
        while pos + len(src.a) < end and not src.err:
            if len(src.a) >= n: put(n); pos += n
            v = src.lv[-1] if src.lv else -80; print(f'\r{(pos + len(src.a)) / n:6.2f}分 {v:6.1f}dBFS |{"#" * max(0, min(40, int((v + 80) / 2))):40}|', end='', flush=True); time.sleep(.2)
    except KeyboardInterrupt: pass
    while len(src.a) >= n: put(n); pos += n
    b = len(src.a) // HOP * HOP
    if b >= RATE: put(b); pos += b
    print(f'\n{pos / n:.1f}分を保存しました: {d}'); print(f'注意: 音の途切れが{src.gap}回ありました') if src.gap else None; print('注意:', src.err) if src.err else None; return pos
def show():
    if not any(OUT.glob('*/*.wav')): return print('まだ録音がありません')
    for d in sorted(x for x in OUT.glob('*') if x.name == 'back' or (x / 'log.jsonl').exists()):
        if d.name == 'back':
            q = {}
            for p in d.glob('*.wav'): q[p.name.split('_')[0]] = q.get(p.name.split('_')[0], 0) + (p.stat().st_size - 44) / 2 / RATE / 60
            print('周りの音', {k: f'{v:.1f}分' for k, v in q.items()})
        else: n = [f[0] for f in files(d)]; print(f'声 {d.name}:', ' '.join(f'{w}={n.count(i)}' for i, w in enumerate(WORDS)))
def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); q = p.add_subparsers(dest='mode', required=True); w = q.add_parser('words', help='言葉を読む'); w.add_argument('--takes', type=int, default=20); w.add_argument('--who', default='a'); w.add_argument('--words')
    b = q.add_parser('back', help='周りの音を録る'); b.add_argument('name'); b.add_argument('--min', type=float, default=30); l = q.add_parser('list', help='集まった数'); l.add_argument('--words'); a = p.parse_args()
    if getattr(a, 'words', None): setting(a.words)
    if a.mode == 'list': return show()
    n = a.who if a.mode == 'words' else a.name
    if not (n.isascii() and n.isalnum()) or (a.mode == 'words' and n == 'back'): sys.exit('名前は英数字にしてください(back は使えません)')
    print('マイクを準備しています(数秒かかります)'); m = Mic(); awake(True)
    try:
        m.wait()
        if a.mode == 'back': back(n, a.min, m)
        else: s = Session(m, n, a.takes); window(s); print(f'今回{s.saved}個。残り{s.left()}個'); print(f'注意: 音の途切れが{m.gap}回ありました') if m.gap else None
    finally: awake(False); m.close()
if __name__ == '__main__': main()
