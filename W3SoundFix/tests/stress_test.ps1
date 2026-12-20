# Stress test in a 32-bit "fake War3", using the plugin's own reconnect step (W3SoundFix.TestHooks.Reconnect:
# Miles mutex + open-driver check + release/reacquire). All audio is silence at volume 0.
#   A. silent 2D and 3D samples (Miles Fast 2D provider) loop while one thread keeps changing them (like the game)
#      and another thread reconnects again and again (like the plugin). Every reconnect must succeed and the
#      samples must keep playing.
#   B. the "game" turns its sound off and on (close/open the driver) again and again while the plugin thread keeps
#      reconnecting. Nothing may crash; a closed driver must be skipped, an open one reconnected.
#   C. after AIL_shutdown the plugin must see the sound as closed.
param([int]$Cycles = 25, [int]$Toggles = 60, [string]$WorkDir)
$ErrorActionPreference = 'Stop'
if ([IntPtr]::Size -ne 4) { throw 'run this in 32-bit PowerShell' }
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$game = Split-Path -Parent $root
if (-not $WorkDir) { $WorkDir = $env:TEMP }
$t = Join-Path $WorkDir ('W3SoundFix-stress-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Force (Join-Path $t 'miles') | Out-Null
Copy-Item (Join-Path $game 'Mss32.dll') $t
Copy-Item (Join-Path $game 'redist\miles\*') (Join-Path $t 'miles')
Copy-Item (Join-Path $game 'JNService\Cirnix.JassNative.Runtime.dll') $t   # found by probing if ever needed
Copy-Item (Join-Path $root 'bin\W3SoundFix.dll') $t
$null = [Reflection.Assembly]::LoadFrom((Join-Path $t 'W3SoundFix.dll'))

$src = @'
using System;
using System.Diagnostics;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;

namespace ST {
  [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate int I0();
  [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate IntPtr PS([MarshalAs(UnmanagedType.LPStr)] string s);
  [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate IntPtr POpen(uint f, int b, int c, uint fl);
  [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate IntPtr PP(IntPtr p);
  [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate int IP(IntPtr p);
  [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate void VP(IntPtr p);
  [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate void VPI(IntPtr p, int v);
  [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate int INamed(IntPtr s, [MarshalAs(UnmanagedType.LPStr)] string suffix, IntPtr image, int size, int block);
  [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate int IPP(IntPtr s, IntPtr image);
  [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate void VPFFF(IntPtr s, float x, float y, float z);
  [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate int IEnum(ref uint next, out uint dest, out IntPtr name);
  [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate int IU(uint p);
  [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate IntPtr PU(uint p);
  [UnmanagedFunctionPointer(CallingConvention.StdCall)] public delegate void VU(uint p);

  public static class S {
    [DllImport("kernel32", CharSet = CharSet.Unicode, SetLastError = true)] static extern IntPtr LoadLibraryW(string p);
    [DllImport("kernel32", CharSet = CharSet.Ansi)] static extern IntPtr GetProcAddress(IntPtr h, string n);
    static IntPtr m;
    static TD F<TD>(string n) where TD : class { IntPtr p = GetProcAddress(m, n); if (p == IntPtr.Zero) throw new Exception("missing " + n); return Marshal.GetDelegateForFunctionPointer(p, typeof(TD)) as TD; }

    static byte[] SilentWav(int rate, int ms) {
      int samples = rate * ms / 1000, data = samples * 2;
      var b = new byte[44 + data];
      Encoding.ASCII.GetBytes("RIFF").CopyTo(b, 0); BitConverter.GetBytes(36 + data).CopyTo(b, 4);
      Encoding.ASCII.GetBytes("WAVEfmt ").CopyTo(b, 8); BitConverter.GetBytes(16).CopyTo(b, 16);
      BitConverter.GetBytes((short)1).CopyTo(b, 20); BitConverter.GetBytes((short)1).CopyTo(b, 22);
      BitConverter.GetBytes(rate).CopyTo(b, 24); BitConverter.GetBytes(rate * 2).CopyTo(b, 28);
      BitConverter.GetBytes((short)2).CopyTo(b, 32); BitConverter.GetBytes((short)16).CopyTo(b, 34);
      Encoding.ASCII.GetBytes("data").CopyTo(b, 36); BitConverter.GetBytes(data).CopyTo(b, 40);
      return b;
    }

    public static bool Result;

    public static string Run(string dir, int cycles, int toggles) {
      var log = new StringBuilder();
      Type hooks = null;
      foreach (var a in AppDomain.CurrentDomain.GetAssemblies()) if (a.GetName().Name == "W3SoundFix") hooks = a.GetType("W3SoundFix.TestHooks");
      if (hooks == null) throw new Exception("plugin not loaded");
      var reconnect = (Func<int>)Delegate.CreateDelegate(typeof(Func<int>), hooks.GetMethod("Reconnect"));
      var soundOpen = (Func<bool>)Delegate.CreateDelegate(typeof(Func<bool>), hooks.GetMethod("SoundOpen"));
      bool ok = true;

      m = LoadLibraryW(System.IO.Path.Combine(dir, "Mss32.dll"));
      F<PS>("_AIL_set_redist_directory@4")(System.IO.Path.Combine(dir, "miles") + "\\");
      F<I0>("_AIL_startup@0")();
      var open = F<POpen>("_AIL_open_digital_driver@16"); var closeDig = F<VP>("_AIL_close_digital_driver@4");
      IntPtr dig = open(44100, 16, 2, 0);
      if (dig == IntPtr.Zero) throw new Exception("open failed");
      var alloc = F<PP>("_AIL_allocate_sample_handle@4"); var init = F<VP>("_AIL_init_sample@4");
      var setNamed = F<INamed>("_AIL_set_named_sample_file@20"); var loop = F<VPI>("_AIL_set_sample_loop_count@8");
      var vol = F<VPI>("_AIL_set_sample_volume@8"); var pan = F<VPI>("_AIL_set_sample_pan@8");
      var start = F<VP>("_AIL_start_sample@4"); var status = F<IP>("_AIL_sample_status@4");
      var enum3d = F<IEnum>("_AIL_enumerate_3D_providers@12"); var open3d = F<IU>("_AIL_open_3D_provider@4"); var close3d = F<VU>("_AIL_close_3D_provider@4");
      var alloc3d = F<PU>("_AIL_allocate_3D_sample_handle@4");
      var set3dinfo = F<IPP>("_AIL_set_3D_sample_info@8"); var wavinfo = F<IPP>("_AIL_WAV_info@8");
      var start3d = F<VP>("_AIL_start_3D_sample@4"); var status3d = F<IP>("_AIL_3D_sample_status@4");
      var loop3d = F<VPI>("_AIL_set_3D_sample_loop_count@8"); var pos3d = F<VPFFF>("_AIL_set_3D_position@16");

      // ---- A ----
      byte[] wav = SilentWav(22050, 400);
      IntPtr img = Marshal.AllocHGlobal(wav.Length); Marshal.Copy(wav, 0, img, wav.Length);
      var s2 = new IntPtr[6];
      for (int i = 0; i < s2.Length; i++) { s2[i] = alloc(dig); init(s2[i]); setNamed(s2[i], ".wav", img, wav.Length, 0); loop(s2[i], 0); vol(s2[i], 0); start(s2[i]); }
      uint next = 0, prov, fast = 0; IntPtr pn;
      while (enum3d(ref next, out prov, out pn) != 0) if (Marshal.PtrToStringAnsi(pn) == "Miles Fast 2D Positional Audio") fast = prov;
      int r3 = open3d(fast);
      IntPtr info = Marshal.AllocHGlobal(256);
      for (int k = 0; k < 256; k++) Marshal.WriteByte(info, k, 0);
      wavinfo(img, info);
      var s3 = new IntPtr[6];
      for (int i = 0; i < s3.Length; i++) { s3[i] = alloc3d(fast); set3dinfo(s3[i], info); loop3d(s3[i], 0); pos3d(s3[i], i * 10f, 0f, 5f); start3d(s3[i]); }
      Thread.Sleep(300);
      bool openA = soundOpen();
      log.AppendLine("A: open 3D provider -> " + r3 + "; plugin sees sound open: " + openA);
      ok &= r3 == 0 && openA;

      int okA = 0, badA = 0; bool doneA = false;
      var cycler = new Thread(() => {
        var rnd = new Random(7);
        for (int c = 0; c < cycles; c++) { int r = reconnect(); if (r == 11) okA++; else badA++; Thread.Sleep(rnd.Next(5, 120)); }
        doneA = true;
      });
      cycler.SetApartmentState(ApartmentState.MTA);
      var sw = Stopwatch.StartNew(); long ops = 0; float x = 0;
      cycler.Start();
      while (!doneA && sw.ElapsedMilliseconds < 60000) {
        for (int i = 0; i < s2.Length; i++) { vol(s2[i], 0); pan(s2[i], (int)(ops % 128)); if (status(s2[i]) != 4) start(s2[i]); ops++; }
        for (int i = 0; i < s3.Length; i++) { pos3d(s3[i], x, 0f, 5f); if (status3d(s3[i]) != 4) start3d(s3[i]); ops++; }
        x += 0.5f; if (x > 50) x = -50;
      }
      bool joined = cycler.Join(5000);
      Thread.Sleep(500);
      int playing2 = 0, playing3 = 0;
      for (int i = 0; i < s2.Length; i++) if (status(s2[i]) == 4) playing2++;
      for (int i = 0; i < s3.Length; i++) if (status3d(s3[i]) == 4) playing3++;
      log.AppendLine("A: reconnects ok=" + okA + " bad=" + badA + " joined=" + joined + " in " + sw.ElapsedMilliseconds + " ms; game-thread ops=" + ops
        + "; 2D playing " + playing2 + "/" + s2.Length + ", 3D playing " + playing3 + "/" + s3.Length);
      ok &= joined && badA == 0 && okA == cycles && playing2 == s2.Length && playing3 == s3.Length;
      close3d(fast);
      closeDig(dig);
      bool openAfterClose = soundOpen();
      int rAfterClose = reconnect();
      log.AppendLine("A: after the game closed its driver: plugin sees sound open: " + openAfterClose + ", reconnect -> " + rAfterClose + " (-1 = skipped)");
      ok &= !openAfterClose && rAfterClose == -1;

      // ---- B ----
      int okB = 0, skipB = 0, badB = 0, opened = 0, openFail = 0; bool stopB = false;
      var cyc2 = new Thread(() => { while (!stopB) { int r = reconnect(); if (r == 11) okB++; else if (r == -1) skipB++; else badB++; } });
      cyc2.SetApartmentState(ApartmentState.MTA);
      cyc2.Start();
      var rnd2 = new Random(11); IntPtr cur = IntPtr.Zero; sw.Restart();
      for (int k = 0; k < toggles; k++) {
        cur = open(44100, 16, 2, 0);
        if (cur == IntPtr.Zero) { openFail++; continue; }
        opened++;
        Thread.Sleep(rnd2.Next(0, 40));
        if (k < toggles - 1) { closeDig(cur); cur = IntPtr.Zero; Thread.Sleep(rnd2.Next(0, 15)); }
      }
      stopB = true;
      bool joinedB = cyc2.Join(10000);
      int last = reconnect();
      log.AppendLine("B: " + opened + " opens (" + openFail + " failed) in " + sw.ElapsedMilliseconds + " ms; plugin reconnects ok=" + okB + " skipped(closed)=" + skipB + " bad=" + badB
        + " joined=" + joinedB + "; final reconnect on the open driver -> " + last);
      ok &= joinedB && badB == 0 && openFail == 0 && okB > 0 && last == 11;

      // ---- C ----
      if (cur != IntPtr.Zero) closeDig(cur);
      F<I0>("_AIL_shutdown@0")();
      bool openAfterShutdown = soundOpen();
      int rAfterShutdown = reconnect();
      log.AppendLine("C: after AIL_shutdown: plugin sees sound open: " + openAfterShutdown + ", reconnect -> " + rAfterShutdown);
      ok &= !openAfterShutdown && rAfterShutdown == -1;
      Result = ok;
      return log.ToString();
    }
  }
}
'@
Add-Type -TypeDefinition $src -Language CSharp
[ST.S]::Run($t, $Cycles, $Toggles)
if ([ST.S]::Result) { 'STRESS PASS' } else { 'STRESS FAIL' }
