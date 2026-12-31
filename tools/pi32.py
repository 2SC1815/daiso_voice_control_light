#!/usr/bin/env python3
"""refs/pi32v2-isa のアセンブラ・リンカを起動する。WindowsにはSIGPIPEがなく本体が起動時に止まるので、代わりの値を入れる。
使い方: python tools/pi32.py as a.s -o a.o"""
import runpy, signal, sys
from pathlib import Path
if not hasattr(signal, 'SIGPIPE'): signal.SIGPIPE = signal.SIGTERM   # SIG_DFLに設定されるだけなので害はない
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'refs' / 'pi32v2-isa'))
sys.argv[0] = 'pi32v2isa'
runpy.run_module('pi32v2isa', run_name='__main__')
