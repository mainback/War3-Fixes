# Functional test in a 32-bit "fake War3": a copy of the game's Mss32.dll opens sound the way War3
# does, then the plugin is created and initialized the way JN does it. Checks:
#   1. healthy sound stream  -> the plugin leaves it alone
#   2. dead stream (driver released behind its back) -> the plugin reconnects it to the default device
#   3. War3 closed its sound -> the plugin leaves Miles' stale driver handle alone
#   4. sound opened again with a new driver and that stream dies -> reconnected with the new driver
#   5. OnProgramExit stops the worker
# -WaitSeconds N keeps the fake War3 running N more seconds (before step 5) so a real device switch can be tried.
param([int]$WaitSeconds = 0, [string]$WorkDir)
$ErrorActionPreference = 'Stop'
if ([IntPtr]::Size -ne 4) { throw 'run this in 32-bit PowerShell (C:\Windows\SysWOW64\WindowsPowerShell\v1.0\powershell.exe)' }
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$game = Split-Path -Parent $root
if (-not $WorkDir) { $WorkDir = $env:TEMP }
$t = Join-Path $WorkDir ('W3SoundFix-test-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Force (Join-Path $t 'miles') | Out-Null
Copy-Item (Join-Path $game 'Mss32.dll') $t
Copy-Item (Join-Path $game 'redist\miles\*') (Join-Path $t 'miles')
Copy-Item (Join-Path $game 'JNService\Cirnix.JassNative.Runtime.dll') $t
Copy-Item (Join-Path $root 'bin\W3SoundFix.dll') $t
$env:W3SOUNDFIX_LOGDIR = $t

$src = @'
using System;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;

namespace FT {
  [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate int FnInt0();
  [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate IntPtr FnSetRedist([MarshalAs(UnmanagedType.LPStr)] string dir);
  [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate IntPtr FnOpenDig(uint freq, int bits, int ch, uint flags);
  [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate void FnVoidP(IntPtr p);
  [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate int FnIntP(IntPtr p);

  public enum EDataFlow { eRender = 0, eCapture = 1 }
  public enum ERole { eConsole = 0, eMultimedia = 1, eCommunications = 2 }
  [StructLayout(LayoutKind.Sequential)] public struct PROPERTYKEY { public Guid fmtid; public int pid; }
  [StructLayout(LayoutKind.Explicit, Size = 24)] public struct PROPVARIANT { [FieldOffset(0)] public ushort vt; [FieldOffset(8)] public IntPtr p; }
  [ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] public class MMDeviceEnumeratorCo { }
  [ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  public interface IMMDeviceEnumerator {
    [PreserveSig] int EnumAudioEndpoints(EDataFlow f, int mask, out IMMDeviceCollection c);
    [PreserveSig] int GetDefaultAudioEndpoint(EDataFlow f, ERole r, out IMMDevice d);
  }
  [ComImport, Guid("0BD7A1BE-7A1A-44DB-8397-CC5392387B5E"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  public interface IMMDeviceCollection { [PreserveSig] int GetCount(out int n); [PreserveSig] int Item(int i, out IMMDevice d); }
  [ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  public interface IMMDevice {
    [PreserveSig] int Activate([MarshalAs(UnmanagedType.LPStruct)] Guid iid, int ctx, IntPtr p, [MarshalAs(UnmanagedType.IUnknown)] out object o);
    [PreserveSig] int OpenPropertyStore(int access, out IPropertyStore ps);
    [PreserveSig] int GetId([MarshalAs(UnmanagedType.LPWStr)] out string id);
  }
  [ComImport, Guid("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  public interface IPropertyStore { [PreserveSig] int GetCount(out int n); [PreserveSig] int GetAt(int i, out PROPERTYKEY k); [PreserveSig] int GetValue(ref PROPERTYKEY k, out PROPVARIANT v); }
  [ComImport, Guid("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  public interface IAudioSessionManager2 { [PreserveSig] int GetAudioSessionControl(IntPtr g, int f, out IntPtr c); [PreserveSig] int GetSimpleAudioVolume(IntPtr g, int f, out IntPtr v); [PreserveSig] int GetSessionEnumerator(out IAudioSessionEnumerator e); }
  [ComImport, Guid("E2F5BB11-0570-40CA-ACDD-3AA01277DEE8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  public interface IAudioSessionEnumerator { [PreserveSig] int GetCount(out int n); [PreserveSig] int GetSession(int i, out IAudioSessionControl2 s); }
  [ComImport, Guid("bfb7ff88-7239-4fc9-8fa2-07c950be9c6d"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
  public interface IAudioSessionControl2 {
    [PreserveSig] int GetState(out int s); [PreserveSig] int GetDisplayName([MarshalAs(UnmanagedType.LPWStr)] out string s);
    [PreserveSig] int SetDisplayName([MarshalAs(UnmanagedType.LPWStr)] string s, IntPtr c); [PreserveSig] int GetIconPath([MarshalAs(UnmanagedType.LPWStr)] out string s);
    [PreserveSig] int SetIconPath([MarshalAs(UnmanagedType.LPWStr)] string s, IntPtr c); [PreserveSig] int GetGroupingParam(out Guid g);
    [PreserveSig] int SetGroupingParam(IntPtr g, IntPtr c); [PreserveSig] int RegisterAudioSessionNotification(IntPtr n);
    [PreserveSig] int UnregisterAudioSessionNotification(IntPtr n); [PreserveSig] int GetSessionIdentifier([MarshalAs(UnmanagedType.LPWStr)] out string s);
    [PreserveSig] int GetSessionInstanceIdentifier([MarshalAs(UnmanagedType.LPWStr)] out string s); [PreserveSig] int GetProcessId(out uint pid);
  }

  public static class Host {
    [DllImport("kernel32", CharSet = CharSet.Unicode, SetLastError = true)] static extern IntPtr LoadLibraryW(string p);
    [DllImport("kernel32", CharSet = CharSet.Ansi)] static extern IntPtr GetProcAddress(IntPtr h, string n);
    static TD Fn<TD>(IntPtr m, string n) where TD : class { IntPtr p = GetProcAddress(m, n); if (p == IntPtr.Zero) throw new Exception("missing " + n); return Marshal.GetDelegateForFunctionPointer(p, typeof(TD)) as TD; }
    public static IntPtr Dig;
    static FnIntP release; static FnVoidP closeDig; static FnInt0 shutdown; static FnOpenDig openDig;
    public static void Open(string dir) {
      IntPtr m = LoadLibraryW(System.IO.Path.Combine(dir, "Mss32.dll"));
      if (m == IntPtr.Zero) throw new Exception("LoadLibrary Mss32 failed " + Marshal.GetLastWin32Error());
      Fn<FnSetRedist>(m, "_AIL_set_redist_directory@4")(System.IO.Path.Combine(dir, "miles") + "\\");
      Fn<FnInt0>(m, "_AIL_startup@0")();
      release = Fn<FnIntP>(m, "_AIL_digital_handle_release@4");
      closeDig = Fn<FnVoidP>(m, "_AIL_close_digital_driver@4");
      shutdown = Fn<FnInt0>(m, "_AIL_shutdown@0");
      openDig = Fn<FnOpenDig>(m, "_AIL_open_digital_driver@16");
      Reopen();
    }
    public static void Reopen() {
      Dig = openDig(44100, 16, 2, 0);
      if (Dig == IntPtr.Zero) throw new Exception("AIL_open_digital_driver failed");
    }
    public static int Release() { return release(Dig); }
    // like War3 turning its sound off: the driver is closed, Miles stays started (its "primary" pointer goes stale)
    public static void CloseDriver() { closeDig(Dig); Dig = IntPtr.Zero; }
    public static void Close() { if (Dig != IntPtr.Zero) closeDig(Dig); shutdown(); }

    static string Name(IMMDevice d) {
      IPropertyStore ps; if (d.OpenPropertyStore(0, out ps) != 0) return "?";
      PROPERTYKEY k = new PROPERTYKEY(); k.fmtid = new Guid("a45c254e-df1c-4efd-8020-67d146a850e0"); k.pid = 14; PROPVARIANT v;
      if (ps.GetValue(ref k, out v) != 0) return "?"; return v.vt == 31 ? Marshal.PtrToStringUni(v.p) : "?";
    }
    public static string DefaultId() {
      var en = (IMMDeviceEnumerator)new MMDeviceEnumeratorCo(); IMMDevice d;
      if (en.GetDefaultAudioEndpoint(EDataFlow.eRender, ERole.eConsole, out d) != 0) return null;
      string id; d.GetId(out id); return id;
    }
    // "name: playing/idle" list for this process; activeId = id of a device with an Active session
    public static string Sessions(out string activeId) {
      activeId = null; uint me = (uint)Process.GetCurrentProcess().Id; var sb = new StringBuilder();
      var en = (IMMDeviceEnumerator)new MMDeviceEnumeratorCo(); IMMDeviceCollection col; en.EnumAudioEndpoints(EDataFlow.eRender, 1, out col);
      int n; col.GetCount(out n);
      for (int i = 0; i < n; i++) {
        IMMDevice d; col.Item(i, out d); object o;
        if (d.Activate(new Guid("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F"), 0x17, IntPtr.Zero, out o) != 0) continue;
        IAudioSessionEnumerator se; ((IAudioSessionManager2)o).GetSessionEnumerator(out se); int sn; se.GetCount(out sn);
        for (int j = 0; j < sn; j++) {
          IAudioSessionControl2 sc; se.GetSession(j, out sc); uint pid; sc.GetProcessId(out pid); if (pid != me) continue;
          int st; sc.GetState(out st); string id; d.GetId(out id);
          if (sb.Length > 0) sb.Append(", ");
          sb.Append(Name(d) + (st == 1 ? " playing" : " idle"));
          if (st == 1 && activeId == null) activeId = id;
        }
      }
      return sb.Length == 0 ? "no stream" : sb.ToString();
    }
  }
}
'@
Add-Type -TypeDefinition $src -Language CSharp

$fail = 0
function Test-That([bool]$cond, [string]$what) { if ($cond) { "  PASS  $what" } else { $script:fail++; "  FAIL  $what" } }
function Get-Log { if (Test-Path "$t\W3SoundFix.log") { [IO.File]::ReadAllText("$t\W3SoundFix.log", [Text.Encoding]::UTF8) } else { '' } }
function Get-Sessions { $a = $null; $s = [FT.Host]::Sessions([ref]$a); return @{ Text = $s; Active = $a } }

[FT.Host]::Open($t)
Start-Sleep -Milliseconds 700
$s = Get-Sessions
"fake War3 sound after open: " + $s.Text
Test-That ($s.Active -eq [FT.Host]::DefaultId()) 'fake War3 plays on the default device after open'

$asm = [Reflection.Assembly]::LoadFrom((Join-Path $t 'W3SoundFix.dll'))
$plugin = [Activator]::CreateInstance($asm.GetType('W3SoundFix.SoundFixPlugin'))
$iplugin = $asm.GetReferencedAssemblies() | Where-Object { $_.Name -eq 'Cirnix.JassNative.Runtime' }
Test-That ($plugin -is [Cirnix.JassNative.Runtime.Plugin.IPlugin]) 'plugin object is a JN IPlugin'
$plugin.Initialize()
$sw = [Diagnostics.Stopwatch]::StartNew()
while (-not [W3SoundFix.TestHooks]::Watching -and $sw.ElapsedMilliseconds -lt 5000) { Start-Sleep -Milliseconds 100 }
Test-That ([W3SoundFix.TestHooks]::Watching) 'plugin registered for device notifications'
$plugin.OnGameLoad()

# 1. healthy
[W3SoundFix.TestHooks]::Trigger('test 1 healthy')
Start-Sleep -Milliseconds 2600
Test-That ((Get-Log) -match '\[test 1 healthy\] War3가 이미 .+에서 소리를 냄') 'healthy stream is left alone'
Test-That ([W3SoundFix.TestHooks]::Reconnects -eq 0) 'no reconnect for a healthy stream'

# 2. dead stream
"release behind the plugin's back -> " + [FT.Host]::Release()
Start-Sleep -Milliseconds 600
"fake War3 sound now: " + (Get-Sessions).Text
[W3SoundFix.TestHooks]::Trigger('test 2 dead stream')
Start-Sleep -Milliseconds 3600
$s = Get-Sessions
"fake War3 sound after plugin: " + $s.Text
Test-That ((Get-Log) -match '\[test 2 dead stream\] .+\(으\)로 재연결: .* -> OK') 'dead stream is reconnected (log says OK)'
Test-That ($s.Active -eq [FT.Host]::DefaultId()) 'fake War3 plays on the default device again'
Test-That ([W3SoundFix.TestHooks]::Reconnects -eq 1) 'exactly one reconnect'

# 3. War3 closed its sound (sound off): Miles still hands out the old, freed driver; the plugin must not touch it
[FT.Host]::CloseDriver()
Start-Sleep -Milliseconds 400
"fake War3 sound after closing its driver: " + (Get-Sessions).Text
[W3SoundFix.TestHooks]::Trigger('test 3 sound closed')
Start-Sleep -Milliseconds 2600
Test-That ((Get-Log) -match '\[test 3 sound closed\] War3 소리가 열려 있지 않음') 'closed sound is recognised (stale handle not used)'
Test-That ([W3SoundFix.TestHooks]::Reconnects -eq 1) 'no reconnect while the sound is closed'

# 4. War3 opened its sound again (new driver), then that stream dies too -> reconnect with the new driver
[FT.Host]::Reopen()
Start-Sleep -Milliseconds 700
"release the new driver behind the plugin's back -> " + [FT.Host]::Release()
Start-Sleep -Milliseconds 600
[W3SoundFix.TestHooks]::Trigger('test 4 reopened, dead')
Start-Sleep -Milliseconds 3600
$s = Get-Sessions
"fake War3 sound after plugin: " + $s.Text
Test-That ((Get-Log) -match '\[test 4 reopened, dead\] .+\(으\)로 재연결: .* -> OK') 'reopened sound is reconnected (log says OK)'
Test-That ($s.Active -eq [FT.Host]::DefaultId()) 'fake War3 plays on the default device again (new driver)'
Test-That ([W3SoundFix.TestHooks]::Reconnects -eq 2) 'two reconnects in all'

if ($WaitSeconds -gt 0) {
  "---- now switch the output device (e.g. unplug/plug, or pick another output in Windows); watching $WaitSeconds s ----"
  $seen = (Get-Log).Length
  $end = (Get-Date).AddSeconds($WaitSeconds)
  while ((Get-Date) -lt $end) {
    Start-Sleep -Milliseconds 500
    $log = Get-Log
    if ($log.Length -gt $seen) { $log.Substring($seen).TrimEnd(); $seen = $log.Length }
  }
  $s = Get-Sessions
  "fake War3 sound at the end: " + $s.Text
  Test-That ($s.Active -eq [FT.Host]::DefaultId()) 'after the real switch, fake War3 plays on the current default device'
}

# 5. exit
$plugin.OnProgramExit()
Start-Sleep -Milliseconds 300
Test-That (-not [W3SoundFix.TestHooks]::Watching) 'OnProgramExit stops the worker'
Test-That ((Get-Log) -match '\d\s+감시 끝\r?\n$') 'log ends with stop'
[FT.Host]::Close()

"---- plugin log ($t\W3SoundFix.log) ----"
Get-Log
if ($fail -eq 0) { 'FUNC PASS' } else { "FUNC FAIL ($fail)" }
