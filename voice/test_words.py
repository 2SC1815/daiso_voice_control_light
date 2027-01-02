#!/usr/bin/env python3
"""言葉の設定(words.py)と、判定と採点の手順を、小さな例で確かめる。数秒。録音もCコンパイラも使わない"""
import numpy as np
import net, words
BASE = 'key A 0xCD\nkey V 0xE9 repeat\nkey B 0xB5\nwake 起動 wake\ncmd はい hai B\ncmd 上げて ageru V\ncmd いいえ iie A\ncmd うん un B\nother 猫\nunseen 犬\n'
def bad(t):
    try: words.Words(t)
    except ValueError as e: return str(e)
    raise AssertionError(f'誤りを見つけられない: {t!r}')
def t_read():                                        # 番号の付き方。repeat のキーは後ろに回る
    w = words.Words('﻿'.strip('﻿') + '# 説明\n\n' + BASE); assert w.K == 5 and w.NC == 7 and [k[0] for k in w.keys] == ['A', 'B', 'V'] and w.key_of == [0, 1, 2, 0, 1] and w.group == [[3], [1, 4], [2]] and w.other == ['猫'] and w.unseen == ['犬']
def t_default(): w = words.load(words.Path(__file__).with_name('words.txt')); assert w.K == 10 and len(w.keys) == 5 and w.spoken[0] == 'コンピューター'
def t_errors():                                      # 書き間違いを見つける
    for t in ('foo\n', BASE + 'wake 二つめ two\n', BASE + 'cmd はい hai2 B\n', BASE + 'cmd 右 hai B\n', BASE + 'cmd 右 migi C\n', BASE + 'key C 0x01\n', BASE + 'key A 0x01\n', BASE + 'cmd 右\n', BASE + 'cmd 右 みぎ B\n', BASE + 'key C zz\n', BASE + 'other 大きな 声\n', 'key A 0xCD\nwake 起動 wake\n', BASE.replace('0xB5', '0x10000'), BASE + ''.join(f'key K{i} 0x{i + 1:02X}\ncmd 語{i} w{i} K{i}\n' for i in range(6)), BASE + ''.join(f'cmd 語{i} w{i} B\n' for i in range(40)), BASE + 'cmd 右 a"b B\n'): bad(t)
def t_judge():                                       # 起動してから5秒だけ、コマンドを受け付ける
    w = words.Words(BASE); p = np.zeros((400, w.NC)); p[:, 6] = 1
    def say(i, c): p[i:i + 8] = 0; p[i:i + 8, c] = 1
    say(5, 1); say(20, 0); say(40, 2); say(60, 3); say(100, 0); say(240, 1); assert [c for _, c in net.judge(p, w.group)] == ['W', 2, 'W']; say(200, 4); assert [c for _, c in net.judge(p, w.group)] == ['W', 2, 'W', 1]
def t_network():                                     # 言葉の数と幅を変えて、学習、整数への変換、計算が通る。やさしい例なら区別できる
    g = np.random.default_rng(1); NC = 5; Y = g.integers(0, NC, 1280); X = g.normal(0, 200, (1280, 74, 10)); X[np.arange(1280), :, Y] += 900; o = net.train(X.astype(np.int32), Y, NC, 16, 10, 1, show=lambda *a, **k: None); z = net.qfwd(o, net.norm(X[:200].astype(np.int64), o['N'])); assert z.shape[2] == NC and (z[:, 0].argmax(1) == Y[:200]).mean() > .95, (z[:, 0].argmax(1) == Y[:200]).mean()
if __name__ == '__main__':
    for k, f in [(k, f) for k, f in globals().items() if k.startswith('t_')]: f(); print('合格', k[2:])
