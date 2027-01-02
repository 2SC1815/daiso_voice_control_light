"""言葉とキーの設定(words.txt)を読む。ほかのプログラムは、ここで決まる番号を使う。
番号: 0=ウェイクワード、1〜K-1=コマンド、K=その他、K+1=無音。NC=K+2 がネットの出力の数"""
import os, sys
from pathlib import Path

class Words:
    def __init__(s, text):
        s.text = text; s.spoken, s.label, keyname, s.other, s.unseen, keys = [], [], [], [], [], []
        for n, l in enumerate(text.splitlines(), 1):
            q = l.split()
            if not q or q[0].startswith('#'): continue
            kind, a = q[0], q[1:]
            try:
                if kind == 'key':
                    u = int(a[1], 16); assert 0 < u < 0x10000 and a[2:] in ([], ['repeat']), 'キーの書き方'
                    keys.append((a[0], u, len(a) > 2))
                elif kind == 'wake': assert len(a) == 2 and not s.spoken, 'wake は、cmd より先に1つだけ書く'; s.spoken.append(a[0]); s.label.append(a[1])
                elif kind == 'cmd': assert len(a) == 3 and s.spoken, 'cmd の書き方'; s.spoken.append(a[0]); s.label.append(a[1]); keyname.append(a[2])
                elif kind in ('other', 'unseen'): assert len(a) == 1, '言葉に空白は使えない'; getattr(s, kind).append(a[0])
                else: raise AssertionError('行の先頭の種類')
            except (AssertionError, IndexError, ValueError) as e: raise ValueError(f'言葉の設定の{n}行目: {e}: {l}') from None
        s.keys = sorted(keys, key=lambda k: k[2])                # 続けて押すキーを後ろに集める(順番はそのまま)
        names = [k[0] for k in s.keys]; every = s.spoken + s.other + s.unseen; s.K = len(s.spoken); s.NC = s.K + 2
        def need(ok, why):
            if not ok: raise ValueError(f'言葉の設定: {why}')
        need(s.K >= 2, 'wake と cmd を1つ以上書く'); need(1 <= len(names) <= 8, 'key は1〜8種類'); need(s.NC <= 40, '言葉は38個まで')
        need(len(set(every)) == len(every), '同じ言葉が2回ある'); need(len(set(names)) == len(names) and len(set(s.label)) == s.K, '同じ名前が2回ある')
        need(all(x.isascii() and x.isprintable() and not set(x) & set('"\\') and len(x) <= 16 for x in names + s.label), '名前は英数字で16文字まで'); need(all(l.replace('-', '').isalnum() for l in s.label), '表示名は英数字と-だけ')
        need(all(k in names for k in keyname), f'key にない名前: {[k for k in keyname if k not in names]}'); need(set(names) == set(keyname), f'使っていないkey: {[k for k in names if k not in keyname]}')
        s.key_of = [0] + [names.index(k) for k in keyname]       # 言葉の番号 → キーの番号
        s.group = [[i for i in range(1, s.K) if s.key_of[i] == k] for k in range(len(names))]      # キーの番号 → 言葉の番号

FILE = Path(os.environ.get('VOICE_WORDS') or Path(__file__).resolve().parent / 'words.txt')
def load(path=FILE):
    try: return Words(Path(path).read_text(encoding='utf-8-sig'))
    except (OSError, ValueError) as e: sys.exit(str(e))
