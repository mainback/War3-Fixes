// W3SoundFix - JN (Cirnix.JassNative) plugin for Warcraft III 1.28.5 with Miles Sound System 6.1d.
//
// Problem: War3 opens its sound once (Miles -> DirectSoundCreate(NULL) = the default device at that
// moment). When the Windows output device changes (USB <-> Bluetooth, headphones off/on), the sound
// stays on the old device or dies, and only a War3 restart brought it back.
//
// Fix: watch Core Audio device notifications. A short while after a change, if War3 is not playing
// on the current default output device, call Miles' own AIL_digital_handle_release and
// AIL_digital_handle_reacquire on War3's digital driver. Reacquire creates DirectSound again with
// the NULL (default) device, so the sound moves to the current default device. The whole step runs
// under Miles' own mutex (AIL_lock_mutex), which every Miles API call takes, so it cannot overlap the
// game's own sound calls. AIL_primary_digital_driver keeps returning a driver even after the game
// closed it, so under that mutex the plugin first checks Miles' list of open drivers and does nothing
// when War3's driver is not on it. Those internal addresses are pinned to one Mss32.dll (SHA256 below).
//
// It does not read or change Game.dll code or memory. Log: JNService\logs\W3SoundFix.log

using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using Cirnix.JassNative.Runtime.Plugin;

[assembly: AssemblyTitle("W3SoundFix - reconnect War3 sound when the output device changes")]
[assembly: AssemblyProduct("W3SoundFix")]
[assembly: AssemblyVersion("1.0.0.0")]
[assembly: AssemblyFileVersion("1.0.0.0")]

namespace W3SoundFix
{
    public sealed class SoundFixPlugin : IPlugin
    {
        public void Initialize() { Engine.Start(); }
        public void OnGameLoad() { Engine.Log("Game.dll 올라옴"); }
        public void OnMapLoad() { }
        public void OnMapEnd() { }
        public void OnProgramExit() { Engine.Stop(); }
    }

    /// <summary>Entry points for the offline tests (not used by JN).</summary>
    public static class TestHooks
    {
        public static void Start() { Engine.Start(); }
        public static void Stop() { Engine.Stop(); }
        public static void Trigger(string reason) { Engine.Trigger(reason, 0); }
        public static string LogFile { get { return Engine.LogFile; } }
        public static int Checks { get { return Engine.Checks; } }
        public static int Reconnects { get { return Engine.Reconnects; } }
        public static bool Watching { get { return Engine.Watching; } }
        /// <summary>The plugin's reconnect step alone: -1 when War3's sound is not open (nothing done), else release*10+reacquire.</summary>
        public static int Reconnect()
        {
            string why;
            if (!Mss.Ready(out why)) throw new InvalidOperationException(why);
            int rel, acq;
            return Mss.Reconnect(out rel, out acq) ? rel * 10 + acq : -1;
        }
        public static bool SoundOpen()
        {
            string why;
            if (!Mss.Ready(out why)) throw new InvalidOperationException(why);
            return Mss.SoundOpen();
        }
    }

    internal static class Engine
    {
        public const string Version = "1.0.0";
        const int DebounceMs = 1500;   // wait for the device switch to settle
        const int RetryMs = 2500;
        const int MaxRetries = 3;

        static Thread worker;
        static volatile bool stopping;
        static readonly AutoResetEvent wake = new AutoResetEvent(false);
        static readonly object gate = new object();
        static bool pending;
        static int dueTick;
        static string pendingReason;
        static int pendingRetry;
        static NotificationClient client;          // kept alive while registered
        static readonly object logGate = new object();
        static readonly int myPid = Process.GetCurrentProcess().Id;
        static string settledDefault, settledOn;   // last outcome where War3 kept playing off the default

        public static string LogFile;
        public static int Checks, Reconnects;
        public static volatile bool Watching;

        public static void Start()
        {
            lock (gate)
            {
                if (worker != null) return;
                stopping = false;
                worker = new Thread(Run);
                worker.IsBackground = true;
                worker.Name = "W3SoundFix";
                worker.SetApartmentState(ApartmentState.MTA);
                worker.Start();
            }
        }

        public static void Stop()
        {
            Thread w;
            lock (gate) { w = worker; }
            stopping = true;
            wake.Set();
            if (w != null && w != Thread.CurrentThread) w.Join(500);
        }

        // Called from Core Audio notification threads: only record the event and wake the worker.
        public static void Trigger(string reason, int retry)
        {
            lock (gate)
            {
                pending = true;
                pendingReason = reason;
                pendingRetry = retry;
                dueTick = Environment.TickCount + (retry > 0 ? RetryMs : DebounceMs);
            }
            wake.Set();
        }

        static void Run()
        {
            try
            {
                InitLog();
                Log("W3SoundFix " + Version + " 시작, pid " + myPid);
                // CoCreateInstance straight to the interface: "new SomeComImportClass()" breaks when another
                // module in War3 already created MMDeviceEnumerator through its own ComImport class.
                IMMDeviceEnumerator en;
                Guid clsid = CLSID_MMDeviceEnumerator, iid = IID_IMMDeviceEnumerator;
                int chr = CoCreateInstance(ref clsid, IntPtr.Zero, 0x17, ref iid, out en);
                if (chr != 0 || en == null) { Log("장치 목록(MMDeviceEnumerator)을 열지 못함 0x" + chr.ToString("X8")); return; }
                client = new NotificationClient();
                int hr = en.RegisterEndpointNotificationCallback(client);
                Watching = hr == 0;
                Log(Watching ? "출력 장치 변화 감시 시작" : "장치 알림 등록 실패 0x" + hr.ToString("X8"));
                Log("기본 출력 장치: " + Name(en, DefaultRenderId(en)));
                bool mssChecked = false;
                while (!stopping)
                {
                    wake.WaitOne(500);
                    if (stopping) break;
                    if (!mssChecked && Mss.Loaded())
                    {
                        // once, soon after Game.dll (and with it Mss32.dll) is loaded: say whether the fix can work here
                        string w;
                        Mss.Ready(out w);
                        mssChecked = true;
                    }
                    string reason = null;
                    int retry = 0;
                    lock (gate)
                    {
                        if (pending && unchecked(Environment.TickCount - dueTick) >= 0)
                        {
                            pending = false;
                            reason = pendingReason;
                            retry = pendingRetry;
                        }
                    }
                    if (reason == null) continue;
                    try { Check(en, reason, retry); }
                    catch (Exception ex) { Log("[" + reason + "] 오류: " + ex.GetType().Name + ": " + ex.Message); }
                }
                if (Watching) en.UnregisterEndpointNotificationCallback(client);
                Watching = false;
                Log("감시 끝");
            }
            catch (Exception ex)
            {
                Log("작업 스레드 오류: " + ex);
            }
        }

        static void Check(IMMDeviceEnumerator en, string reason, int retry)
        {
            Checks++;
            string def = DefaultRenderId(en);
            if (def == null) { Log("[" + reason + "] 아직 출력 장치가 없음, 기다림"); return; }
            string why;
            if (!Mss.Ready(out why)) { Log("[" + reason + "] " + why); return; }
            if (!Mss.SoundOpen()) { Log("[" + reason + "] War3 소리가 열려 있지 않음(소리 끔?), 할 일 없음"); return; }

            string playingOn;
            string before = Sessions(en, out playingOn);
            if (playingOn == def) { Log("[" + reason + "] War3가 이미 " + Name(en, def) + "에서 소리를 냄"); return; }
            if (playingOn != null && def == settledDefault && playingOn == settledOn)
            {
                Log("[" + reason + "] 지난번 재연결 뒤처럼 War3가 " + Name(en, playingOn) + "에 남아 있음(앱별 출력 장치 설정?)");
                return;
            }

            int rel, acq;
            if (!Mss.Reconnect(out rel, out acq)) { Log("[" + reason + "] War3 소리가 방금 닫혀 재연결하지 않음"); return; }
            Reconnects++;
            Thread.Sleep(700);
            string nowOn;
            string after = Sessions(en, out nowOn);
            string def2 = DefaultRenderId(en);
            bool ok = nowOn != null && nowOn == def2;
            Log("[" + reason + "] " + Name(en, def) + "(으)로 재연결: release=" + rel + " reacquire=" + acq
                + " | 전: " + before + " | 후: " + after + (ok ? " -> OK" : ""));
            if (ok) { settledDefault = null; settledOn = null; return; }
            if (nowOn != null)
            {
                // Playing, but not on the system default: most likely a per-app device choice in Windows.
                settledDefault = def2; settledOn = nowOn;
                Log("[" + reason + "] War3가 기본 장치가 아닌 " + Name(en, nowOn) + "에서 소리를 냄(앱별 출력 장치 설정?), 그대로 둠");
                return;
            }
            if (retry < MaxRetries) Trigger(reason.Split('|')[0].Trim() + " | 재시도 " + (retry + 1), retry + 1);
            else Log("[" + reason + "] " + MaxRetries + "번 다시 해도 소리가 안 나옴, 필요하면 War3를 다시 켜세요");
        }

        // ---- Core Audio helpers (worker thread only) ----

        static string DefaultRenderId(IMMDeviceEnumerator en)
        {
            IMMDevice d;
            if (en.GetDefaultAudioEndpoint(EDataFlow.eRender, ERole.eConsole, out d) != 0 || d == null) return null;
            string id;
            return d.GetId(out id) == 0 ? id : null;
        }

        static string Name(IMMDeviceEnumerator en, string id)
        {
            if (id == null) return "(none)";
            try
            {
                IMMDevice d;
                if (en.GetDevice(id, out d) != 0 || d == null) return id;
                return FriendlyName(d) ?? id;
            }
            catch { return id; }
        }

        static string FriendlyName(IMMDevice d)
        {
            IPropertyStore ps;
            if (d.OpenPropertyStore(0, out ps) != 0 || ps == null) return null;
            PROPERTYKEY k = new PROPERTYKEY();
            k.fmtid = new Guid("a45c254e-df1c-4efd-8020-67d146a850e0");
            k.pid = 14;
            PROPVARIANT v;
            if (ps.GetValue(ref k, out v) != 0) return null;
            string s = v.vt == 31 ? Marshal.PtrToStringUni(v.p) : null;
            PropVariantClear(ref v);
            return s;
        }

        /// <summary>Lists this process's audio sessions on active output devices; playingOn = id of a device with an Active session.</summary>
        static string Sessions(IMMDeviceEnumerator en, out string playingOn)
        {
            playingOn = null;
            var sb = new StringBuilder();
            IMMDeviceCollection col;
            if (en.EnumAudioEndpoints(EDataFlow.eRender, 1, out col) != 0 || col == null) return "?";
            int n;
            col.GetCount(out n);
            for (int i = 0; i < n; i++)
            {
                IMMDevice d;
                if (col.Item(i, out d) != 0 || d == null) continue;
                object o;
                if (d.Activate(IID_IAudioSessionManager2, 0x17, IntPtr.Zero, out o) != 0 || o == null) continue;
                IAudioSessionEnumerator se;
                if (((IAudioSessionManager2)o).GetSessionEnumerator(out se) != 0 || se == null) continue;
                int sn;
                se.GetCount(out sn);
                for (int j = 0; j < sn; j++)
                {
                    IAudioSessionControl2 sc;
                    if (se.GetSession(j, out sc) != 0 || sc == null) continue;
                    uint pid;
                    if (sc.GetProcessId(out pid) != 0 || pid != (uint)myPid) continue;
                    int st;
                    sc.GetState(out st);
                    string id;
                    d.GetId(out id);
                    if (sb.Length > 0) sb.Append(", ");
                    sb.Append(FriendlyName(d) ?? id).Append(st == 1 ? " 재생 중" : st == 0 ? " 멈춤" : " 끝남");
                    if (st == 1 && playingOn == null) playingOn = id;
                }
            }
            return sb.Length == 0 ? "War3 소리 흐름 없음" : sb.ToString();
        }

        static readonly Guid IID_IAudioSessionManager2 = new Guid("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F");
        static readonly Guid CLSID_MMDeviceEnumerator = new Guid("BCDE0395-E52F-467C-8E3D-C4579291692E");
        static readonly Guid IID_IMMDeviceEnumerator = new Guid("A95664D2-9614-4F35-A746-DE8DB63617E6");
        [DllImport("ole32.dll")] static extern int PropVariantClear(ref PROPVARIANT pv);
        [DllImport("ole32.dll")]
        static extern int CoCreateInstance(ref Guid clsid, IntPtr outer, int clsContext, ref Guid iid,
            [MarshalAs(UnmanagedType.Interface)] out IMMDeviceEnumerator instance);

        // ---- log ----

        static void InitLog()
        {
            string dir = null;
            try { dir = Environment.GetEnvironmentVariable("W3SOUNDFIX_LOGDIR"); } catch { }
            if (string.IsNullOrEmpty(dir))
            {
                try
                {
                    string hack = JnHackPath();
                    if (!string.IsNullOrEmpty(hack)) dir = Path.Combine(hack, "logs");
                }
                catch { }
            }
            if (string.IsNullOrEmpty(dir)) dir = Path.Combine(Path.GetTempPath(), "W3SoundFix");
            try
            {
                Directory.CreateDirectory(dir);
                LogFile = Path.Combine(dir, "W3SoundFix.log");
                var fi = new FileInfo(LogFile);
                if (fi.Exists && fi.Length > 512 * 1024)
                {
                    string old = LogFile + ".old";
                    if (File.Exists(old)) File.Delete(old);
                    File.Move(LogFile, old);
                }
            }
            catch { }
        }

        // Separate method so a missing JN runtime fails inside InitLog's try block, not when InitLog is compiled.
        [System.Runtime.CompilerServices.MethodImpl(System.Runtime.CompilerServices.MethodImplOptions.NoInlining)]
        static string JnHackPath() { return Cirnix.JassNative.Runtime.PluginSystem.HackPath; }

        public static void Log(string s)
        {
            string line = DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss.fff") + "  " + s;
            try { Trace.WriteLine("[W3SoundFix] " + s); } catch { }
            if (LogFile == null) return;
            lock (logGate)
            {
                try { File.AppendAllText(LogFile, line + "\r\n", new UTF8Encoding(true)); } catch { }
            }
        }
    }

    /// <summary>Miles Sound System 6.1d (Mss32.dll), already loaded in War3.</summary>
    internal static class Mss
    {
        // War3 1.28.5's Mss32.dll (Miles 6.1d, 353,768 bytes). The internal addresses below were read from this
        // exact file in a test process (open/close drivers, watch its data section); any other file is left alone.
        const string KnownSha256 = "CC142B9D8B5223E2720C6440CB7A124C0A80D2FB04ECF59AD7331DFD6E3CB51F";
        const int OpenDriverListRva = 0x518F0;  // first open HDIGDRIVER (new ones go to the front); 0 when none is open
        const int PrimaryDriverRva = 0x52B40;   // what AIL_primary_digital_driver returns; AIL_close_digital_driver leaves it stale
        const int NextDriverOffset = 0xCC;      // HDIGDRIVER -> next open driver
        const int MutexOnRva = 0x518D8;         // 1 = Miles takes its API mutex (the default)

        [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate IntPtr PtrArgFn(IntPtr p);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate int IntArgFn(IntPtr p);
        [UnmanagedFunctionPointer(CallingConvention.StdCall)] delegate void VoidFn();
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] static extern IntPtr GetModuleHandleW(string name);
        [DllImport("kernel32.dll", CharSet = CharSet.Ansi, BestFitMapping = false)] static extern IntPtr GetProcAddress(IntPtr mod, string name);
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] static extern int GetModuleFileNameW(IntPtr mod, StringBuilder buf, int size);

        static readonly object gate = new object();
        static IntPtr module;
        static PtrArgFn primary;
        static IntArgFn release, reacquire;
        static VoidFn lockMutex, unlockMutex;
        static volatile string refused;
        static volatile bool ready;

        public static bool Loaded() { return GetModuleHandleW("Mss32.dll") != IntPtr.Zero; }

        public static bool Ready(out string why)
        {
            why = null;
            if (ready) return true;
            lock (gate)
            {
                if (ready) return true;
                if (refused != null) { why = refused; return false; }
                IntPtr m = GetModuleHandleW("Mss32.dll");
                if (m == IntPtr.Zero) { why = "Mss32.dll이 아직 안 올라옴"; return false; }
                var sb = new StringBuilder(520);
                GetModuleFileNameW(m, sb, sb.Capacity);
                string path = sb.ToString(), ver = "", hash;
                try { ver = (FileVersionInfo.GetVersionInfo(path).FileVersion ?? "").Trim(); } catch { }
                try { hash = Sha256(path); } catch (Exception ex) { hash = "(읽기 실패: " + ex.Message + ")"; }
                if (hash != KnownSha256)
                    return Refuse("Mss32.dll(판 '" + ver + "')이 시험한 War3 1.28.5용 파일과 달라 아무것도 하지 않음: " + path, out why);
                IntPtr a = GetProcAddress(m, "_AIL_primary_digital_driver@4");
                IntPtr b = GetProcAddress(m, "_AIL_digital_handle_release@4");
                IntPtr c = GetProcAddress(m, "_AIL_digital_handle_reacquire@4");
                IntPtr d = GetProcAddress(m, "_AIL_lock_mutex@0");
                IntPtr e = GetProcAddress(m, "_AIL_unlock_mutex@0");
                if (a == IntPtr.Zero || b == IntPtr.Zero || c == IntPtr.Zero || d == IntPtr.Zero || e == IntPtr.Zero)
                    return Refuse("Mss32.dll에 필요한 함수가 없음, 아무것도 하지 않음", out why);
                if (Marshal.ReadInt32(m, MutexOnRva) != 1)
                    return Refuse("Miles 잠금(뮤텍스)이 꺼져 있어 안전하게 재연결할 수 없음, 아무것도 하지 않음", out why);
                primary = (PtrArgFn)Marshal.GetDelegateForFunctionPointer(a, typeof(PtrArgFn));
                release = (IntArgFn)Marshal.GetDelegateForFunctionPointer(b, typeof(IntArgFn));
                reacquire = (IntArgFn)Marshal.GetDelegateForFunctionPointer(c, typeof(IntArgFn));
                lockMutex = (VoidFn)Marshal.GetDelegateForFunctionPointer(d, typeof(VoidFn));
                unlockMutex = (VoidFn)Marshal.GetDelegateForFunctionPointer(e, typeof(VoidFn));
                module = m;
                ready = true;
                Engine.Log("Mss32.dll 6.1d 확인(War3 1.28.5용 파일): " + path);
                return true;
            }
        }

        static bool Refuse(string msg, out string why)
        {
            refused = msg;
            why = msg;
            Engine.Log(msg);
            return false;
        }

        static string Sha256(string path)
        {
            using (var fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
            using (var sha = System.Security.Cryptography.SHA256.Create())
                return BitConverter.ToString(sha.ComputeHash(fs)).Replace("-", "");
        }

        /// <summary>Only while holding Miles' mutex: War3's driver if it is really open, else IntPtr.Zero.</summary>
        static IntPtr OpenDriverLocked()
        {
            IntPtr dig = primary(IntPtr.Zero);   // with NULL it only returns the current one (checked on 6.1d)
            if (dig == IntPtr.Zero) return IntPtr.Zero;
            if (Marshal.ReadIntPtr(module, PrimaryDriverRva) != dig)
            {
                // the pinned file makes this impossible; if it ever happens, stop for good
                ready = false;
                string w;
                Refuse("Mss32.dll 안쪽 구조가 시험한 것과 달라 이제부터 아무것도 하지 않음", out w);
                return IntPtr.Zero;
            }
            IntPtr p = Marshal.ReadIntPtr(module, OpenDriverListRva);
            for (int i = 0; i < 64 && p != IntPtr.Zero; i++)
            {
                if (p == dig) return dig;
                p = Marshal.ReadIntPtr(p, NextDriverOffset);
            }
            return IntPtr.Zero;   // War3 closed it: the handle is stale, never touch it
        }

        public static bool SoundOpen()
        {
            lockMutex();
            try { return OpenDriverLocked() != IntPtr.Zero; }
            finally { unlockMutex(); }
        }

        /// <summary>Release and reacquire War3's open driver within one hold of Miles' mutex. False (nothing done) when the sound is not open.</summary>
        public static bool Reconnect(out int rel, out int acq)
        {
            rel = 0; acq = 0;
            lockMutex();
            try
            {
                IntPtr dig = OpenDriverLocked();
                if (dig == IntPtr.Zero) return false;
                rel = release(dig);
                acq = reacquire(dig);
                return true;
            }
            finally { unlockMutex(); }
        }
    }

    [ComVisible(true)]
    public sealed class NotificationClient : IMMNotificationClient
    {
        static bool IsRender(string id) { return id != null && id.StartsWith("{0.0.0.", StringComparison.Ordinal); }
        static string StateName(int s) { return s == 1 ? "켜짐" : s == 2 ? "사용 안 함" : s == 4 ? "사라짐" : s == 8 ? "연결 끊김" : s.ToString(); }

        public int OnDeviceStateChanged(string deviceId, int newState)
        {
            if (IsRender(deviceId)) Engine.Trigger("출력 장치 " + StateName(newState), 0);
            return 0;
        }
        public int OnDeviceAdded(string deviceId)
        {
            if (IsRender(deviceId)) Engine.Trigger("출력 장치 추가됨", 0);
            return 0;
        }
        public int OnDeviceRemoved(string deviceId)
        {
            if (IsRender(deviceId)) Engine.Trigger("출력 장치 제거됨", 0);
            return 0;
        }
        public int OnDefaultDeviceChanged(EDataFlow flow, ERole role, string defaultDeviceId)
        {
            if (flow == EDataFlow.eRender && role == ERole.eConsole) Engine.Trigger("기본 출력 장치 바뀜", 0);
            return 0;
        }
        public int OnPropertyValueChanged(string deviceId, PROPERTYKEY key) { return 0; }
    }

    // ---- Core Audio interop ----

    public enum EDataFlow { eRender = 0, eCapture = 1, eAll = 2 }
    public enum ERole { eConsole = 0, eMultimedia = 1, eCommunications = 2 }

    [StructLayout(LayoutKind.Sequential)]
    public struct PROPERTYKEY { public Guid fmtid; public int pid; }

    [StructLayout(LayoutKind.Explicit, Size = 24)]
    public struct PROPVARIANT { [FieldOffset(0)] public ushort vt; [FieldOffset(8)] public IntPtr p; }

    [ComImport, Guid("7991EEC9-7E89-4D85-8390-6C703CEC60C0"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    public interface IMMNotificationClient
    {
        [PreserveSig] int OnDeviceStateChanged([MarshalAs(UnmanagedType.LPWStr)] string deviceId, int newState);
        [PreserveSig] int OnDeviceAdded([MarshalAs(UnmanagedType.LPWStr)] string deviceId);
        [PreserveSig] int OnDeviceRemoved([MarshalAs(UnmanagedType.LPWStr)] string deviceId);
        [PreserveSig] int OnDefaultDeviceChanged(EDataFlow flow, ERole role, [MarshalAs(UnmanagedType.LPWStr)] string defaultDeviceId);
        [PreserveSig] int OnPropertyValueChanged([MarshalAs(UnmanagedType.LPWStr)] string deviceId, PROPERTYKEY key);
    }

    [ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    internal interface IMMDeviceEnumerator
    {
        [PreserveSig] int EnumAudioEndpoints(EDataFlow dataFlow, int stateMask, out IMMDeviceCollection devices);
        [PreserveSig] int GetDefaultAudioEndpoint(EDataFlow dataFlow, ERole role, out IMMDevice endpoint);
        [PreserveSig] int GetDevice([MarshalAs(UnmanagedType.LPWStr)] string id, out IMMDevice device);
        [PreserveSig] int RegisterEndpointNotificationCallback([MarshalAs(UnmanagedType.Interface)] IMMNotificationClient client);
        [PreserveSig] int UnregisterEndpointNotificationCallback([MarshalAs(UnmanagedType.Interface)] IMMNotificationClient client);
    }

    [ComImport, Guid("0BD7A1BE-7A1A-44DB-8397-CC5392387B5E"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    internal interface IMMDeviceCollection
    {
        [PreserveSig] int GetCount(out int count);
        [PreserveSig] int Item(int index, out IMMDevice device);
    }

    [ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    internal interface IMMDevice
    {
        [PreserveSig] int Activate([MarshalAs(UnmanagedType.LPStruct)] Guid iid, int clsCtx, IntPtr activationParams, [MarshalAs(UnmanagedType.IUnknown)] out object iface);
        [PreserveSig] int OpenPropertyStore(int access, out IPropertyStore properties);
        [PreserveSig] int GetId([MarshalAs(UnmanagedType.LPWStr)] out string id);
        [PreserveSig] int GetState(out int state);
    }

    [ComImport, Guid("886d8eeb-8cf2-4446-8d02-cdba1dbdcf99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    internal interface IPropertyStore
    {
        [PreserveSig] int GetCount(out int count);
        [PreserveSig] int GetAt(int index, out PROPERTYKEY key);
        [PreserveSig] int GetValue(ref PROPERTYKEY key, out PROPVARIANT value);
        [PreserveSig] int SetValue(ref PROPERTYKEY key, ref PROPVARIANT value);
        [PreserveSig] int Commit();
    }

    [ComImport, Guid("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    internal interface IAudioSessionManager2
    {
        [PreserveSig] int GetAudioSessionControl(IntPtr sessionGuid, int streamFlags, out IntPtr sessionControl);
        [PreserveSig] int GetSimpleAudioVolume(IntPtr sessionGuid, int streamFlags, out IntPtr audioVolume);
        [PreserveSig] int GetSessionEnumerator(out IAudioSessionEnumerator sessionEnum);
    }

    [ComImport, Guid("E2F5BB11-0570-40CA-ACDD-3AA01277DEE8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    internal interface IAudioSessionEnumerator
    {
        [PreserveSig] int GetCount(out int count);
        [PreserveSig] int GetSession(int index, out IAudioSessionControl2 session);
    }

    [ComImport, Guid("bfb7ff88-7239-4fc9-8fa2-07c950be9c6d"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    internal interface IAudioSessionControl2
    {
        [PreserveSig] int GetState(out int state);
        [PreserveSig] int GetDisplayName([MarshalAs(UnmanagedType.LPWStr)] out string name);
        [PreserveSig] int SetDisplayName([MarshalAs(UnmanagedType.LPWStr)] string name, IntPtr eventContext);
        [PreserveSig] int GetIconPath([MarshalAs(UnmanagedType.LPWStr)] out string path);
        [PreserveSig] int SetIconPath([MarshalAs(UnmanagedType.LPWStr)] string path, IntPtr eventContext);
        [PreserveSig] int GetGroupingParam(out Guid groupingParam);
        [PreserveSig] int SetGroupingParam(IntPtr groupingParam, IntPtr eventContext);
        [PreserveSig] int RegisterAudioSessionNotification(IntPtr notifications);
        [PreserveSig] int UnregisterAudioSessionNotification(IntPtr notifications);
        [PreserveSig] int GetSessionIdentifier([MarshalAs(UnmanagedType.LPWStr)] out string id);
        [PreserveSig] int GetSessionInstanceIdentifier([MarshalAs(UnmanagedType.LPWStr)] out string id);
        [PreserveSig] int GetProcessId(out uint processId);
    }
}
