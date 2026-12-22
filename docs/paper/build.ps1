# 論文の下書き（main.tex）を PDF にする。LuaLaTeX で2回処理する（参照番号を確定させるため）。
# 使い方：PowerShell で  .\docs\paper\build.ps1
# 必要なもの：MiKTeX（または TeX Live）。MiKTeX は足りないパッケージを自動で取得する設定にしておく。
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$lualatex = (Get-Command lualatex -ErrorAction SilentlyContinue).Source
if (-not $lualatex) {
    $cand = "$env:LOCALAPPDATA\Programs\MiKTeX\miktex\bin\x64\lualatex.exe"
    if (Test-Path $cand) { $lualatex = $cand }
}
if (-not $lualatex) { throw "lualatex が見つかりません。MiKTeX を入れてください（docs/HANDOFF.md を参照）。" }

& $lualatex -interaction=nonstopmode -halt-on-error main.tex | Out-Null
& $lualatex -interaction=nonstopmode -halt-on-error main.tex | Select-Object -Last 2
Select-String -Path main.log -Pattern "Overfull|undefined" | ForEach-Object { $_.Line }
