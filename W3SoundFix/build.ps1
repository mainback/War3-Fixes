# Builds bin\W3SoundFix.dll with the .NET Framework C# compiler against the game's JN runtime.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$game = Split-Path -Parent $root
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework\v4.0.30319\csc.exe'
$runtime = Join-Path $game 'JNService\Cirnix.JassNative.Runtime.dll'
$src = Join-Path $root 'src\W3SoundFix.cs'
$out = Join-Path $root 'bin\W3SoundFix.dll'
New-Item -ItemType Directory -Force (Join-Path $root 'bin') | Out-Null
& $csc /nologo /target:library /platform:anycpu /optimize+ /warn:4 /codepage:65001 "/reference:$runtime" "/out:$out" $src
if ($LASTEXITCODE -ne 0) { throw "csc failed ($LASTEXITCODE)" }
$f = Get-Item $out
"{0}  {1} bytes  SHA256 {2}" -f $f.Name, $f.Length, (Get-FileHash $out -Algorithm SHA256).Hash
