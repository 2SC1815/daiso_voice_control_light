#!/usr/bin/env python3
"""ライトの読み書きをするコマンド。Pico(jlisp)が給電して書き込みモードに入れ、読み書きはPCがライトのUSBで直接行う。

  python tools/light.py setup                       Picoに専用プログラムを入れる(最初の1回。ボタン操作は不要)
  python tools/light.py doctor                      配線と通信を順に調べ、直し方を示す
  python tools/light.py id                          チップID、鍵、フラッシュ、中身の種類を表示する
  python tools/light.py dump [出力.bin]             512KBを2回読み、一致したら保存する
  python tools/light.py verify ファイル.bin [番地]   ファイルとフラッシュを比べる(番地を省くと0)
  python tools/light.py write 番地 ファイル.bin      書いて照合する(0x02000〜0x7DFFFだけ)
  python tools/light.py app code.bin                 ユーザープログラムを、ブートローダーから起動する形で書く
  python tools/light.py install                      ブートローダーを書く(0x01000の4KBだけ。以後はPicoなしでも書き換えられる)
  python tools/light.py restore ROMダンプ.bin             ROMダンプと違う所だけを書き戻す
  python tools/light.py boot | off                   普段の起動をさせる | 給電を切る

書く命令は、必ず ROMダンプを取る → 計画を示す → 確認を求める → 4KBごとに書いて照合 → 512KB全体を照合 の順に進む。
  --usb      ISPを使わず、ブートローダーからUSBだけで入る(Picoがつながっていれば、給電にだけ使う)
  --dry-run  計画を示すだけで書かない     --yes  確認を省く     --stay  書いた後に再起動しない
Picoがないときは、ブートローダー入りのライトをUSBに挿し直すと、そのまま使える。
終了コード: 0 成功、1 失敗、2 使い方の間違い、3 書く前に中止"""
import argparse, contextlib, ctypes, hashlib, io, json, struct, sys, threading, time
from pathlib import Path
root = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(root / 'tools'), str(root / 'refs/jl-uboot-tool')]
SIZE, SECTOR, HEAD, DFU, CODE, USER, USER_END = 0x80000, 0x1000, 0x1100, 0x1000, 0x1220, 0x2000, 0x7E000
UF2, RESIDENT = root / 'pico/jlisp/jlisp.uf2', root / 'firmware/bootloader/build/code.bin'
BOOT_OK = {'c2bbf3c4d2141bbdb5bebb755ecd6c047ba7fd653fe4886c113953a285c6aeb4'}      # 動作を確認した起動プログラム(0x00000〜0x010FF)のSHA-256。鍵には左右されない
VID, PID, PRODUCT, MAGIC = 0xCAFE, 0x4004, 'JLDFU test', b'JLDFU\x01\x5a\xa5'
class Stop(Exception): 'まだ書いていない段階での中止'
class Fail(Exception): '失敗。書きかけの可能性がある'
class Lost(Exception): '通信のエラー。つなぎ直せば続けられる'
say = lambda *a: print(*a, flush=True)
sha = lambda b: hashlib.sha256(b).hexdigest()

# ---- フラッシュの中身 ----------------------------------------------------------
def crypt(b, addr, key):
    """addrはフラッシュの番地。ライトの鍵で暗号化と復号をする(同じ計算)"""
    from jltech.cipher import cipher_bytes, jl_enc_cipher
    o = bytearray()
    for i in range(0, len(b), 32): o += cipher_bytes(jl_enc_cipher, b[i:i + 32], key ^ ((addr - HEAD + i) >> 2 & 0xFFFF))
    return bytes(o)
def crc(b): from jltech.crc import jl_crc16; return jl_crc16(bytes(b))
def head(raw, key):
    """ヘッダを読む。鍵が違うか、想定した作りでなければNone"""
    h = crypt(raw[HEAD:HEAD + 64], HEAD, key); a, b = (struct.unpack_from('<HHIIBBH16s', h, i) for i in (0, 32))
    ok = a[7].startswith(b'app_area_head\0') and b[7].startswith(b'app.bin\0') and a[0] == crc(h[2:32]) and a[2] == 0x1E00120 and b[2] == CODE - HEAD
    return (a, b) if ok else None
def resident(raw, key):
    """そのライト自身の中身から、0x01000の4KBを作る。ヘッダと、その前にある起動プログラムの最後の部分は変えない"""
    code = RESIDENT.read_bytes(); assert 0 < len(code) <= 0x2000 - CODE
    if not head(raw, key): raise Stop('0x01100のヘッダが想定と違います。このライトの作りは確認できていないので、書きません')
    new = raw[DFU:CODE] + crypt(code + b'\xff' * (0x2000 - CODE - len(code)), CODE, key)
    assert len(new) == SECTOR and crypt(new[CODE - DFU:], CODE, key)[:len(code)] == code; return new
def pack(code, key, name):
    """ユーザープログラムにヘッダを付け、ブートローダーが起動できる形にする"""
    p = struct.pack('<4sIII16s', b'JLUP', len(code), crc(code), 0, name.encode('ascii', 'replace')[:16]) + code
    e = crypt(p + b'\xff' * (-len(p) % 32), USER, key); return e + b'\xff' * (-len(e) % SECTOR)
def describe(raw, key):
    if not head(raw, key): return '不明(ヘッダを読めない)', None
    body = crypt(raw[CODE:USER], CODE, key); code = RESIDENT.read_bytes() if RESIDENT.exists() else None
    if code and body.startswith(code): kind = 'ブートローダー(今の版)'
    elif b'J\0L\0D\0F\0U' in body or b'JLDFU' in body: kind = 'ブートローダー(別の版)'
    else: kind = '純正、またはブートローダーのないプログラム'
    m, n, c = struct.unpack('<4sII', crypt(raw[USER:USER + 32], USER, key)[:12]); user = None
    if m == b'JLUP' and 0 < n <= USER_END - USER - 32:
        p = crypt(raw[USER:USER + (n + 63 & ~31)], USER, key); user = f'{p[16:32].split(bytes(1))[0].decode("ascii", "replace")} {n}バイト ' + ('CRC一致' if crc(p[32:32 + n]) == c else 'CRC不一致')
    return kind, user

# ---- Pico --------------------------------------------------------------------
HINT = {'EXTPOWER': '給電の線に、Pico以外から電圧が来ています。PCのUSBの5V(赤い線)がライトにつながっていないか、すぐに確かめてください。Picoが壊れる恐れがあります',
        'NOPOWER': '給電しても電圧が上がりません。GP16〜19とGP28がライトの5V入力につながっているか、5VとGNDが短絡していないかを確かめてください',
        'ENTRY': 'ライトが応答しません。D+(GP26)とD-(GP27)が逆でないか、断線していないか、GNDがつながっているかを確かめてください',
        'LOAD': '入口は開きますが、プログラムが欠けて届きます。D+とD-の線を短くし、抵抗をライトの近くに置いてください',
        'CANCEL': '中止しました', 'COMMAND': 'Picoのプログラムが古いようです。light.py setup を実行してください'}
class Pico:
    def __init__(self, port): import serial; self.c = serial.Serial(port, 115200, timeout=.05); time.sleep(.1); self.c.reset_input_buffer()
    @staticmethod
    def find():
        """つながっていなければNone。jlisp以外が入っていれば、直し方を示して止まる"""
        import serial, serial.tools.list_ports as L
        p = [x.device for x in L.comports() if x.vid == 0x2E8A]
        if not p: return None
        if len(p) > 1: raise Stop(f'Picoが{len(p)}台見つかりました。1台だけつないでください')
        try: k = Pico(p[0])
        except serial.SerialException: raise Stop(f'{p[0]} を開けません。シリアルの画面など、ほかのソフトを閉じてください')
        k.c.write(b'?\n'); r = k._until(2)            # 別のプログラムは「?」を無視してメニューを出すので、安全に見分けられる
        if 'jlisp=' not in r: k.close(); raise Stop('Picoに専用プログラムが入っていません。light.py setup を実行してください')
        k.info = dict(x.split('=') for x in r.split()[1:]); return k
    def _until(self, sec):
        b = b''; end = time.monotonic() + sec; seen = 0
        while time.monotonic() < end:
            b += self.c.read(256); t = b.decode('utf-8', 'replace').replace('\r', ''); lines = t.split('\n')[:-1]
            for x in lines[seen:]:
                if x[:2] == '# ': say('  Pico:', x[2:])
                elif x[:3] in ('OK ', 'ERR') or x == 'OK': return x
            seen = len(lines)
        return ''
    def cmd(self, name, sec=5):
        import serial
        try: self.c.reset_input_buffer(); self.c.write(name.encode() + b'\n'); r = self._until(sec)
        except serial.SerialException: raise Fail('Picoとの通信が切れました。USBケーブルを確かめてください')
        w = r.split(); v = dict(x.split('=') for x in w if '=' in x)
        if not w: raise Fail('Picoが応答しません。Picoを挿し直してください')
        if w[0] == 'ERR': raise Stop(HINT.get(w[1], w[1]) + ''.join(f'\n  {k} = {x}' for k, x in v.items()))
        return v
    def enter(self): return self.cmd('enter', 60)
    def close(self): self.c.close()

# ---- 書き込みモードのライト(USB) --------------------------------------------------
def timed(f, sec):
    """応答しないドライブで固まらないように、別のスレッドで動かす"""
    r = []
    def g():
        try: r.append((f(), None))
        except Exception as e: r.append((None, e))
    t = threading.Thread(target=g, daemon=True); t.start(); t.join(sec)
    if not r: raise Lost('ドライブが応答しません')
    if r[0][1]: raise r[0][1]
    return r[0][0]
def product(letter):
    """ドライブの製品名を、Windowsへの問い合わせだけで調べる(ほかのドライブには命令を送らない)"""
    k = ctypes.WinDLL('kernel32', use_last_error=True); V, D = ctypes.c_void_p, ctypes.c_uint32
    k.CreateFileW.restype = V; k.CreateFileW.argtypes = [ctypes.c_wchar_p, D, D, V, D, D, V]; k.CloseHandle.argtypes = [V]; k.DeviceIoControl.argtypes = [V, D, V, D, V, D, V, V]
    h = k.CreateFileW(f'\\\\.\\{letter}:', 0, 3, None, 3, 0, None)
    if h == V(-1).value: return ''
    try:
        o, n = ctypes.create_string_buffer(1024), D()
        if not k.DeviceIoControl(h, 0x2D1400, ctypes.create_string_buffer(12), 12, o, 1024, ctypes.byref(n), None): return ''
        s = lambda p: o.raw[p:].split(b'\0')[0].decode('ascii', 'replace').strip() if p else ''
        return ' '.join(s(p) for p in struct.unpack_from('<2I', o.raw, 12))
    finally: k.CloseHandle(h)
def drives():
    r = []
    for x in 'DEFGHIJKLMNOPQRSTUVWXYZ':
        if ctypes.windll.kernel32.GetDriveTypeW(x + ':\\') != 2: continue
        try: p = timed(lambda: product(x), 3)
        except Lost: continue
        if p.startswith('BR25') and 'UBOOT1.00' in p: r.append(x + ':')
    return r
class Usb:
    """ローダーをライトのRAMに入れて、フラッシュを読み書きする"""
    def __init__(self, dev): timed(lambda: self._open(dev), 15)
    def _open(self, dev):
        import yaml; from scsiio import SCSIDev; from jltech.uboot import JL_UBOOT, JL_LoaderV2; from jltech.cipher import cipher_bytes, jl_crc_cipher
        self.d = SCSIDev('\\\\.\\' + dev)
        try:
            data = root / 'refs/jl-uboot-tool/data'; spec = yaml.safe_load((data / 'usb-loaders.yaml').read_text(encoding='utf-8'))['br25']; u = JL_UBOOT(self.d); b = (data / spec['file']).read_bytes()
            for i in range(0, len(b), 512): u.mem_write(spec['address'] + i, b[i:i + 512])
            u.mem_jump(spec['address'], 1); self.l = JL_LoaderV2(self.d); self.key = self.l.chip_key(); o = self.l.online_device(); self.flash_id = o['id']
            if o['type'] != 3: raise Stop(f'フラッシュの種類が想定と違います({o["type"]:#x})')
            self.io = max(256, min(self.l.usb_buffer_size(), SECTOR))
        except BaseException: self.d.close(); raise
    def read(self, a, n): return b''.join(self.l.flash_read(a + i, min(self.io, n - i)) for i in range(0, n, self.io))
    def erase(self, a): assert a % SECTOR == 0; self.l.flash_erase_sector(a)
    def write(self, a, b):
        for i in range(0, len(b), self.io): self.l.flash_write(a + i, b[i:i + self.io])
    def reset(self): self.l.run_app()
    def close(self): self.d.close()

# ---- つなぐ、つなぎ直す ----------------------------------------------------------
class Session:
    """読み書きの途中で通信が切れても、つなぎ直して同じ所から続ける"""
    def __init__(self, pico, opener): self.pico, self.opener, self.dev, self.unit, self.errors = pico, opener, None, None, 0
    def connect(self, fresh=False):
        self.close(); last = None
        for k in range(4):
            try:
                self.dev = self.opener(self.pico, fresh or k > 0); u = (self.dev.key, self.dev.flash_id)
                if self.unit and u != self.unit: self.close(); raise Fail('途中で別のライトに替わったようです。中止します')
                self.unit = u; return self
            except (Lost, OSError, AssertionError) as e: last = e; self.close(); time.sleep(.5)
            except Exception as e:
                if type(e).__name__ != 'SCSIException': raise
                last = e; self.close(); time.sleep(.5)
        raise Fail(f'書き込みモードのライトと通信できません: {last}')
    def close(self):
        if self.dev:
            with contextlib.suppress(Exception): self.dev.close()
        self.dev = None
    def do(self, f, what):
        for k in range(5):
            try: return f(self.dev)
            except Exception as e:
                if not (isinstance(e, (Lost, OSError, AssertionError)) or type(e).__name__ == 'SCSIException'): raise
                self.errors += 1; say(f'  通信エラー({what})。{"つなぎ直して" if k else "少し待って"}続けます'); time.sleep(1)
                if k: self.connect(fresh=True)
        raise Fail(f'通信エラーが続くので中止します({what})')
    def read(self, a, n):
        """64KBずつ読む。エラーのときは、その64KBだけを読み直す"""
        return b''.join(self.do(lambda d, i=i: d.read(a + i, min(0x10000, n - i)), f'{a + i:#07x}の読み出し') for i in range(0, n, 0x10000))
    def full(self):
        """2回読んで一致したものだけを使う"""
        a = self.read(0, SIZE)
        for _ in range(3):
            b = self.read(0, SIZE)
            if a == b and len(a) == SIZE: return a
            say('  2回の読み出しが一致しません。読み直します'); a = b
        raise Fail('読み出しが安定しません。書き込みはしないでください')
    def sector(self, a, b):
        for k in range(4):
            def f(d): d.erase(a); d.write(a, b)
            self.do(f, f'{a:#07x}の書き込み')
            if self.read(a, SECTOR) == b: return
            say(f'  {a:#07x} の照合が不一致。書き直します({k + 1}回目)')
        raise Fail(f'{a:#07x} の照合が一致しません')
def wait_drive(sec):
    end = time.monotonic() + sec
    while time.monotonic() < end:
        d = drives()
        if len(d) > 1: raise Stop('書き込みモードのライトが2台以上あります。1台だけつないでください')
        if d: time.sleep(1); return d[0]              # 現れてすぐは、Windowsの確認と重なってエラーになる
        time.sleep(.2)
    return None
def knock(sec):
    """ブートローダーに書き込み要求を送って、書き込みモードへ移す(Picoがないとき)"""
    import hid; end = time.monotonic() + sec
    while time.monotonic() < end:
        for x in hid.enumerate(VID, PID):
            if x['product_string'] != PRODUCT: continue
            try:
                d = hid.device(); d.open_path(x['path']); r = bytes(d.get_feature_report(0, 65))[-64:]; ok = r[:6] == MAGIC[:6] and d.send_feature_report(b'\0' + MAGIC.ljust(64, b'\0')) > 0; d.close()
                if ok: return True
            except OSError: pass
        time.sleep(.1)
    return False
def open_usb(pico, fresh):
    d = None if fresh and pico else wait_drive(.1)
    if not d and pico:
        r = pico.enter(); d = wait_drive(20)
        if not d: raise Lost('Picoは送り終えましたが、PCにドライブが現れません。ライトのUSBのD+、D-、GNDがPCにつながっているかを確かめてください')
    elif not d:
        if not knock(5):                                # 再起動の直後なら、挿し直さなくても現れる
            say('ブートローダー入りのライトを、USBに挿し直してください(60秒待ちます)')
            if not knock(60): raise Stop('ブートローダーのライトが見つかりません')
        say('ブートローダーが応答しました。USBだけで書き込みモードへ移ります')
        d = wait_drive(20)
        if not d: raise Lost('書き込み用のドライブが現れません')
    return Usb(d)

# ---- 命令 --------------------------------------------------------------------
class Tool:
    def __init__(self, s, out=None, yes=False, dry=False, stay=False, ask=input): self.s, self.out, self.yes, self.dry, self.stay, self.ask = s, Path(out or root / 'backups'), yes, dry, stay, ask
    def save(self, raw, path=None):
        key, fid = self.s.unit; p = Path(path) if path else self.out / f'{time.strftime("%Y%m%d_%H%M%S")}_{key:04X}_{sha(raw)[:8]}.bin'
        if p.exists():
            if p.read_bytes() == raw: return p
            raise Stop(f'{p} がすでにあります。上書きしません')
        p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(raw); kind, user = describe(raw, key)
        p.with_suffix('.json').write_text(json.dumps(dict(key=f'{key:#06x}', flash_id=f'{fid:#08x}', sha256=sha(raw), kind=kind, user=user, settings=sha(raw[USER_END:]), time=time.strftime('%Y-%m-%d %H:%M:%S')), ensure_ascii=False, indent=1), encoding='utf-8')
        if p.read_bytes() != raw: raise Stop('ROMダンプのファイルを保存できません')
        return p
    def id(self):
        key, fid = self.s.unit; raw = self.s.full(); kind, user = describe(raw, key)
        say(f'チップの鍵:       {key:#06x}\nフラッシュ:       ID {fid:#08x}、{1 << (fid & 0xFF) >> 10 if 16 <= fid & 0xFF <= 24 else "?"} KB\n起動プログラム:   {"確認済みの版" if sha(raw[:HEAD]) in BOOT_OK else "未確認の版"} ({sha(raw[:HEAD])[:16]})\n中身:             {kind}\nユーザープログラム:   {user or "なし"}\n512KBのSHA-256:   {sha(raw)}')
        return raw
    def dump(self, path=None): raw = self.s.full(); p = self.save(raw, path); say(f'512KBを2回読み、一致しました。{p}\nSHA-256 {sha(raw)}'); return p
    def verify(self, data, a=0):
        if not data or a < 0 or a + len(data) > SIZE: raise Stop('番地か大きさが、フラッシュの範囲の外です')
        b = self.s.read(a, len(data)); n = [i for i in range(len(data)) if b[i] != data[i]]
        say(f'一致しました({a:#07x}から{len(data)}バイト)' if not n else f'一致しません。違うのは{len(n)}バイト、最初は{a + n[0]:#07x}'); return not n
    def apply(self, build, allow, title):
        """build(今の512KB) が返す512KBに書き換える。allowの外は決して書かない"""
        key, _ = self.s.unit; raw = self.s.full(); new = build(raw); assert len(new) == SIZE
        todo = [a for a in range(0, SIZE, SECTOR) if raw[a:a + SECTOR] != new[a:a + SECTOR]]
        if any(not allow[0] <= a < allow[1] for a in todo): raise Stop('書いてよい範囲の外が変わる計画になりました。書きません')
        if not todo: say('すでに同じ内容です。書くものはありません'); return False
        runs = []
        for a in todo:
            if runs and runs[-1][1] == a: runs[-1][1] = a + SECTOR
            else: runs.append([a, a + SECTOR])
        bak = self.save(raw); say(f'{title}\n  鍵 {key:#06x} のライト。今の中身: {describe(raw, key)[0]}\n  書く場所: ' + '、'.join(f'{a:#07x}〜{b - 1:#07x}' for a, b in runs) + f'({len(todo) * 4}KB)\n  ROMダンプ: {bak}\n  元に戻すには: python tools/light.py restore "{bak}"')
        if self.dry: say('--dry-run なので、書かずに終わります'); return False
        if not self.yes:
            try: a = self.ask('書き込みますか？ 続けるには yes と入力してください: ')
            except EOFError: a = ''
            if a.strip().lower() != 'yes': raise Stop('何も書いていません')
        try:
            for n, a in enumerate(todo): self.s.sector(a, new[a:a + SECTOR]); say(f'  {n + 1}/{len(todo)} {a:#07x} 照合一致') if len(todo) <= 8 or (n + 1) % 16 == 0 or n + 1 == len(todo) else None
            end = self.s.read(0, SIZE); bad = [a for a in range(0, SIZE, SECTOR) if end[a:a + SECTOR] != new[a:a + SECTOR]]
            if bad: raise Fail('最後の512KBの照合で違いが見つかりました: ' + '、'.join(f'{a:#07x}' for a in bad[:8]))
        except (Stop, Fail) as e: raise Fail(f'{e}\n書きかけの可能性があります。もう一度同じ命令を実行するか、restore でROMダンプを書き戻してください\n  ROMダンプ: {bak}')
        say('書き込みに成功しました。512KB全体も照合済みです'); return True
    def write(self, a, data):
        if not data or a < USER or a + len(data) > USER_END: raise Stop(f'書けるのは {USER:#07x}〜{USER_END - 1:#07x} だけです(起動、ブートローダー、設定の場所を守るため)')
        return self.apply(lambda r: r[:a] + data + r[a + len(data):], (USER, USER_END), 'データを書きます')
    def install(self):
        def f(raw):
            if sha(raw[:HEAD]) not in BOOT_OK: raise Stop('起動プログラムが、動作を確認した版と違います。書かずに中止します。dump でROMダンプを取り、先に調べてください')
            return raw[:DFU] + resident(raw, self.s.unit[0]) + raw[USER:]
        return self.apply(f, (DFU, USER), 'ブートローダーを書きます。純正のプログラムは動かなくなります')
    def app(self, code, name):
        def f(raw):
            if not describe(raw, self.s.unit[0])[0].startswith('ブートローダー'): raise Stop('ブートローダーが入っていません。先に light.py install を実行してください')
            img = pack(code, self.s.unit[0], name); return raw[:USER] + img + raw[USER + len(img):]
        if not 0 < len(code) <= USER_END - USER - 32: raise Stop(f'プログラムの大きさは1〜{USER_END - USER - 32}バイトです')
        return self.apply(f, (USER, USER_END), f'ユーザープログラム {name}({len(code)}バイト)を書きます')
    def restore(self, data, meta=None):
        key, _ = self.s.unit
        if len(data) != SIZE: raise Stop('ROMダンプは512KBのファイルを指定してください')
        if meta and int(meta['key'], 0) != key or not head(data, key): raise Stop('このROMダンプは、別の鍵のライトのものか、壊れています。書きません')
        def f(raw):
            if meta and meta['settings'] != sha(raw[USER_END:]): say('注意: 設定の場所(0x7E000〜)がROMダンプと違います。同じライトのROMダンプか、もう一度確かめてください')
            return data
        return self.apply(f, (0, SIZE), 'ROMダンプを書き戻します')
    def boot(self):
        if self.s.pico: self.s.close(); self.s.pico.cmd('on'); say('電源を入れ直し、普段の起動をさせました')
        else:
            with contextlib.suppress(Exception): self.s.dev.reset()
            say('再起動しました')
def seen(sec=12):
    import hid; end = time.monotonic() + sec
    while time.monotonic() < end:
        if any(x['product_string'] == PRODUCT for x in hid.enumerate(VID, PID)): return True
        time.sleep(.1)
    return False
def setup():
    import pico as P, serial
    if not UF2.exists(): raise Stop(f'{UF2} がありません。pico/jlisp をビルドしてください')
    d = P.bootsel()
    if not d:
        try: c = serial.Serial(P.port(), 1200); c.dtr = False; time.sleep(.1); c.close()
        except serial.SerialException: pass
        end = time.monotonic() + 15
        while not d and time.monotonic() < end: time.sleep(.3); d = P.bootsel()
    if not d: raise Stop('Picoが書き込みモードになりません。BOOTSELボタンを押しながら挿し直して、もう一度実行してください')
    with contextlib.suppress(OSError): (d / 'jlisp.uf2').write_bytes(UF2.read_bytes())
    end = time.monotonic() + 10
    while time.monotonic() < end:
        time.sleep(.5)
        with contextlib.suppress(Stop):
            k = Pico.find()
            if k: say('Picoの準備ができました。jlisp', k.info['jlisp']); k.close(); return
    raise Fail('Picoが応答しません。挿し直して、もう一度実行してください')
def doctor(pico):
    if not pico: raise Stop('Picoが見つかりません。USBをつなぐか、BOOTSELを押しながら挿して light.py setup を実行してください')
    say('OK  Pico jlisp', pico.info['jlisp']); r = pico.cmd('id', 20); say(f'OK  給電 {r["rail"]} mV、チップID 0x{r["id"]}(BR25)')
    s = Session(pico, open_usb).connect(fresh=True); say(f'OK  PCとライトのUSB。鍵 {s.unit[0]:#06x}'); t = time.monotonic(); s.full(); say(f'OK  512KBを2回読んで一致({time.monotonic() - t:.1f}秒、通信エラー{s.errors}回)\nすべて正常です'); return s
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument('cmd', choices='setup doctor id dump verify write app install restore boot off'.split()); ap.add_argument('args', nargs='*')
    for x in ('--yes', '--dry-run', '--stay', '--usb'): ap.add_argument(x, action='store_true')
    a = ap.parse_args(); want = dict(dump=(0, 1), verify=(1, 2), write=(2, 2), app=(1, 1), restore=(1, 1)).get(a.cmd, (0, 0))
    if not want[0] <= len(a.args) <= want[1]: ap.error(f'{a.cmd} の引数の数が違います')
    if sys.platform != 'win32': raise Stop('今はWindowsだけに対応しています')
    def load(p):
        try: return Path(p).read_bytes()
        except OSError as e: raise Stop(f'{p} を読めません: {e.strerror}')
    def num(x):
        try: return int(x, 0)
        except ValueError: raise Stop(f'番地が数字ではありません: {x}(例 0x2000)')
    if a.cmd == 'setup': return setup()
    data = load(a.args[-1] if a.cmd == 'write' else a.args[0]) if a.cmd in ('verify', 'write', 'app', 'restore') else None; addr = num(a.args[0]) if a.cmd == 'write' else num(a.args[1]) if a.cmd == 'verify' and len(a.args) > 1 else 0
    if a.cmd == 'write' and (addr < USER or addr + len(data) > USER_END): raise Stop(f'書けるのは {USER:#07x}〜{USER_END - 1:#07x} だけです(起動、ブートローダー、設定の場所を守るため)')
    pico = Pico.find(); s = power = None
    try:
        if a.usb and a.cmd not in ('doctor', 'boot', 'off'):
            if pico: pico.cmd('on'); power, pico = pico, None; say('Picoは給電だけに使います(ISPは使いません)'); time.sleep(1)
        if a.cmd == 'doctor': s = doctor(pico); return
        if a.cmd in ('boot', 'off') and pico: pico.cmd('on' if a.cmd == 'boot' else 'off'); say('電源を入れました' if a.cmd == 'boot' else '給電を切りました'); return
        if a.cmd == 'off': raise Stop('Picoが見つかりません')
        s = Session(pico, open_usb)
        if a.cmd == 'id' and pico: r = pico.cmd('id', 20); say(f'チップID:         0x{r["id"]} (BR25)、給電 {r["rail"]} mV'); s.connect(fresh=True)
        else: s.connect()
        t = Tool(s, yes=a.yes, dry=a.dry_run, stay=a.stay); done = False
        if a.cmd == 'boot': t.boot()
        elif a.cmd == 'id': t.id()
        elif a.cmd == 'dump': t.dump(*a.args)
        elif a.cmd == 'verify': return 0 if t.verify(data, addr) else 1
        elif a.cmd == 'write': done = t.write(addr, data)
        elif a.cmd == 'app': p = Path(a.args[0]).resolve(); done = t.app(data, (p.parent.parent.name if p.name == 'code.bin' else p.stem))
        elif a.cmd == 'install': done = t.install()
        elif a.cmd == 'restore': j = Path(a.args[0]).with_suffix('.json'); done = t.restore(data, json.loads(j.read_text(encoding='utf-8')) if j.exists() else None)
        if done and not a.stay:
            t.boot()
            if a.cmd == 'install': say('ブートローダーがPCに認識されました' if seen() else '注意: ブートローダーがPCに現れません。light.py id で中身を確かめてください')
    finally:
        if s: s.close()
        for x in (pico, power):
            if x: x.close()
if __name__ == '__main__':
    for f in (sys.stdout, sys.stderr): f.reconfigure(encoding='utf-8', errors='replace') if hasattr(f, 'reconfigure') else None
    try: sys.exit(main())
    except Stop as e: say(f'中止: {e}'); sys.exit(3)
    except Fail as e: say(f'失敗: {e}'); sys.exit(1)
    except KeyboardInterrupt: say('\n中断しました。書き込み中だった場合は、同じ命令をもう一度実行してください'); sys.exit(1)
