# 学習用の音声を、Windowsの日本語の合成音声で作る。learn.py から呼ばれる
# 使い方: synth.ps1 -v 声の番号 -out 出力先 -list 一覧のファイル(1行に、ファイル名と言葉。タブ区切り)      -v -1 とすると、使える声の数だけを返す
param([int]$v, [string]$out, [string]$list)
$ErrorActionPreference = 'Stop'
$c = New-Object -ComObject SAPI.SpObjectTokenCategory; $c.SetId('HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech_OneCore\Voices', $false)
$tok = @($c.EnumerateTokens() | ? { $_.Id -match 'jaJP' })
if ($v -lt 0) { $tok.Count; exit }
$s = New-Object -ComObject SAPI.SpVoice; $s.Voice = $tok[$v]; $n = 0
foreach ($line in [IO.File]::ReadAllLines($list)) {
  $name, $word = $line -split "`t"
  foreach ($r in -3, 0, 3) { foreach ($p in -8, 0, 8) {
    $f = New-Object -ComObject SAPI.SpFileStream; $f.Format.Type = 18; $tmp = "$out\${v}_${name}_${r}_$p.tmp"; $f.Open($tmp, 3); $s.AudioOutputStream = $f
    [void]$s.Speak("<rate absspeed='$r'/><pitch absmiddle='$p'>$word</pitch>", 8); $f.Close(); Move-Item -Force $tmp "$out\${v}_${name}_${r}_$p.wav"; $n++
  } }
}
"$($tok[$v].GetDescription()): $n"
