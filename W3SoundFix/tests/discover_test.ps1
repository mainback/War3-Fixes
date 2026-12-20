# Checks that JN's plugin scan (reflection-only load, IPlugin lookup) finds W3SoundFix. Run in 32-bit PowerShell.
param([string]$Dll)
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$game = Split-Path -Parent $root
if (-not $Dll) { $Dll = Join-Path $root 'bin\W3SoundFix.dll' }
$jn = Join-Path $game 'JNService'
[AppDomain]::CurrentDomain.add_ReflectionOnlyAssemblyResolve({
  param($s, $e)
  $n = (New-Object Reflection.AssemblyName($e.Name)).Name
  foreach ($d in @($jn, (Join-Path $jn 'lib'), (Join-Path $jn 'Plugins'))) { $f = Join-Path $d ($n + '.dll'); if (Test-Path $f) { return [Reflection.Assembly]::ReflectionOnlyLoadFrom($f) } }
  try { return [Reflection.Assembly]::ReflectionOnlyLoad($e.Name) } catch { return $null }
})
$ok = $true
$a = [Reflection.Assembly]::ReflectionOnlyLoadFrom($Dll)
"assembly: " + $a.FullName + " runtime " + $a.ImageRuntimeVersion
"references: " + (($a.GetReferencedAssemblies() | ForEach-Object { $_.Name }) -join ', ')
$types = $a.GetTypes()
$plugins = @($types | Where-Object { -not $_.IsAbstract -and -not $_.IsInterface -and ($_.GetInterfaces() | Where-Object { $_.FullName -eq 'Cirnix.JassNative.Runtime.Plugin.IPlugin' }) })
"IPlugin types: " + (($plugins | ForEach-Object { $_.FullName }) -join ', ')
if ($plugins.Count -ne 1) { $ok = $false; "FAIL: expected exactly one IPlugin type" }
foreach ($p in $plugins) {
  $ctor = $p.GetConstructor([Type]::EmptyTypes)
  if (-not $ctor -or -not $p.IsPublic) { $ok = $false; "FAIL: $($p.FullName) needs to be public with a parameterless constructor" }
  $need = 'Initialize', 'OnGameLoad', 'OnMapLoad', 'OnMapEnd', 'OnProgramExit'
  foreach ($m in $need) { if (-not $p.GetMethod($m)) { $ok = $false; "FAIL: missing $m" } }
}
if ($ok) { 'DISCOVER PASS' } else { 'DISCOVER FAIL' }
