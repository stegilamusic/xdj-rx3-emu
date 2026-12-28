// app.cs - the emulator as a Windows program: "XDJ-RX3 Emulator.exe" (built by windows\build.ps1).
//
// It keeps the engine (engine.tar.gz, a small Linux) in a WSL distribution of its own, starts it without windows, waits for the
// console and shows it in a window (WebView2, the Edge engine that comes with Windows 11). On closing it ejects the USB drives, so
// that whatever is left gets written, and stops the engine. The next time the same drives go back into the same ports.
//
// Program: the installation folder, never written to.     Data: %LOCALAPPDATA%\XDJ-RX3 Emulator (engine disk, state, log).
// Tracks and backups: Documents\XDJ-RX3 Emulator.         Every place can be moved with an RX3_APP_* variable, for the tests.
using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Net.Http;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;

[assembly: AssemblyTitle("XDJ-RX3 Emulator")]
[assembly: AssemblyProduct("XDJ-RX3 Emulator")]
[assembly: AssemblyVersion("1.0.4.0")]

/// A problem to explain to the person using the program, with the buttons that lead out of it.
class Trouble : Exception {
  public readonly string Title, Log; public readonly string[] Buttons;
  public Trouble(string title, string text, string log, params string[] buttons) : base(text) { Title = title; Log = log; Buttons = buttons; }
}

static class Env {
  public static string Get(string name, string otherwise) { var v = Environment.GetEnvironmentVariable("RX3_APP_" + name); return string.IsNullOrEmpty(v) ? otherwise : v; }
  public const string Product = "XDJ-RX3 Emulator";
  public static readonly string Program = Get("PROGRAM", AppDomain.CurrentDomain.BaseDirectory);
  public static readonly string Data = Get("DATA", Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), Product));
  public static readonly string User = Get("USER", Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments), Product));
  public static readonly string Distro = Get("DISTRO", "xdj-rx3-emulator");
  public static int Port = int.Parse(Get("PORT", "4480"));       // the first free one from here
  public static string Url { get { return "http://localhost:" + Port; } }
  public static string Api { get { return "http://127.0.0.1:" + Port; } }
  public static readonly string Debug = Get("DEBUG", ""), Hidden = Get("HIDDEN", "");      // for the tests only
  public static readonly string Log = Path.Combine(Data, "start.log"), Memory = Path.Combine(Data, "state.json");
}

/// What the program remembers from one time to the next.
class Memory {
  public int[] bounds; public bool window = false;
  static readonly JavaScriptSerializer Json = new JavaScriptSerializer();
  public static Memory Load() { try { return Json.Deserialize<Memory>(File.ReadAllText(Env.Memory)) ?? new Memory(); } catch { return new Memory(); } }
  public void Save() {
    try { var t = Env.Memory + ".new"; File.WriteAllText(t, Json.Serialize(this)); if (File.Exists(Env.Memory)) File.Replace(t, Env.Memory, null); else File.Move(t, Env.Memory); } catch { }
  }
}

/// The WSL distribution and the emulator in it; nothing about the window.
class Machine {
  static readonly HttpClient Http = new HttpClient(new HttpClientHandler { UseProxy = false }) { Timeout = TimeSpan.FromSeconds(4) };
  static readonly JavaScriptSerializer Json = new JavaScriptSerializer();
  public bool Running; Process engine; readonly List<Process> helpers = new List<Process>(); int round;
  readonly Action<string, string, double> say;
  public Machine(Action<string, string, double> say) { this.say = say; }
  static string T(string s) { return Words.T(s); }

  public static async Task<Dictionary<string, object>> Get(string path) {
    try { return Json.Deserialize<Dictionary<string, object>>(await Http.GetStringAsync(Env.Api + path)); } catch { return null; }
  }
  public static async Task<bool> Post(string path, object body) {
    try { using (var r = await Http.PostAsync(Env.Api + path, new StringContent(Json.Serialize(body), Encoding.UTF8, "application/json"))) return r.IsSuccessStatusCode; } catch { return false; }
  }
  public static List<Dictionary<string, object>> List(Dictionary<string, object> from, string key) {
    object v; return from != null && from.TryGetValue(key, out v) && v is IEnumerable ? ((IEnumerable)v).OfType<Dictionary<string, object>>().ToList() : new List<Dictionary<string, object>>();
  }
  public static bool Yes(Dictionary<string, object> d, string key) { object v; return d != null && d.TryGetValue(key, out v) && v is bool && (bool)v; }
  public static string Text(Dictionary<string, object> d, string key) { object v; return d != null && d.TryGetValue(key, out v) && v != null ? v.ToString() : ""; }

  /// Runs a command without a window; null if it does not finish in time (it is closed), otherwise exit code and text. Absent: it did not even start.
  const int Absent = int.MinValue;
  static async Task<Tuple<int, string>> Run(string exe, string args, double seconds) {
    var info = new ProcessStartInfo(exe, args) { UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true };
    info.EnvironmentVariables["WSL_UTF8"] = "1";                  // otherwise wsl.exe writes its messages in UTF-16
    Process p; try { p = Process.Start(info); } catch (Exception e) { return Tuple.Create(Absent, e.Message); }
    using (p) {
      var text = new StringBuilder(); DataReceivedEventHandler add = (o, e) => { if (e.Data != null) lock (text) text.AppendLine(e.Data); };
      p.OutputDataReceived += add; p.ErrorDataReceived += add; p.BeginOutputReadLine(); p.BeginErrorReadLine();
      if (!await Task.Run(() => p.WaitForExit((int)(seconds * 1000)))) { try { p.Kill(); } catch { } return null; }
      await Task.Run(() => p.WaitForExit(500)); lock (text) return Tuple.Create(p.ExitCode, text.ToString().Trim());
    }
  }

  // ---- the engine: a WSL distribution of its own. The others are never touched
  static readonly string Wsl = Env.Get("WSL", Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System), "wsl.exe"));
  static Task<Tuple<int, string>> Inside(string command, double seconds) { return Run(Wsl, "-d " + Env.Distro + " -u root -e " + command, seconds); }
  static string There(string path) { return "/mnt/" + char.ToLower(path[0]) + path.Substring(2).Replace('\\', '/'); }
  static readonly string Tar = Path.Combine(Env.Program, "engine.tar.gz"), Id = Path.Combine(Env.Program, "engine.id");

  public async Task StartEngine(bool justRestarted) {
    say(T("Starting the engine"), "", 4);
    var id = File.Exists(Id) ? File.ReadAllText(Id).Trim() : "";
    var r = await Inside("cat /opt/rx3/ID", 40);
    if (r == null) throw new Trouble(T("The engine does not answer"), justRestarted ? T("It has been restarted, but it still does not answer. Restart the computer and try again.") : T("Restarting it is usually enough. It takes a few seconds and does not affect other programs."), "", "engine", "retry", "quit");
    if (r.Item1 == 0 && (id == "" || r.Item2 == id)) return;
    if (id == "") throw new Trouble(T("The installation is not complete"), T("Install the emulator again: a file is missing."), Tar, "quit");
    if (RestartPending()) throw new Trouble(T("Restart the computer"), T("Windows Subsystem for Linux (WSL), which the emulator runs on, has just been installed. It starts working after a restart."), "", "retry", "quit");
    var list = await Run(Wsl, "-l -q", 20);
    if (list == null || list.Item1 != 0 && !File.Exists(Wsl)) throw NoWsl("");
    if (list.Item1 == 0 && list.Item2.Split('\n').Any(l => l.Trim() == Env.Distro)) await UpdateEngine(id); else await InstallEngine();
  }

  /// The installer has put WSL in (wsl.ps1) and Windows has not been restarted yet: the key is a volatile one, a restart takes it away.
  static bool RestartPending() { using (var k = Microsoft.Win32.Registry.LocalMachine.OpenSubKey("SOFTWARE\\XDJ-RX3 Emulator restart")) return k != null; }
  static Trouble NoWsl(string log) { return new Trouble(T("Windows needs one more component"), T("The emulator runs on Windows Subsystem for Linux (WSL), which is part of Windows but is not turned on. Install it, restart the computer and open the emulator again."), log, "wsl", "retry", "quit"); }

  async Task InstallEngine() {
    say(T("Installing the engine"), T("Only the first time. It takes about a minute."), 8);
    var disk = Path.Combine(Env.Data, "engine"); Directory.CreateDirectory(disk);
    var creeping = new Progress(say, 8, 34, 40); var r = await Run(Wsl, "--import " + Env.Distro + " \"" + disk + "\" \"" + Tar + "\" --version 2", 600); creeping.Dispose();
    if (r != null && r.Item1 == 0) return;
    var why = r == null ? "" : r.Item2;
    // no WSL, or WSL without its virtual machine: wsl.exe says so in the language of Windows, but the codes are always the same
    if (r == null || r.Item1 == Absent || new[] { "WSL_E_WSL_OPTIONAL_COMPONENT_REQUIRED", "REGDB_E_CLASSNOTREG", "0x8007019e", "0x80370114", "--install", "aka.ms/wsl" }.Any(why.Contains)) throw NoWsl(why);
    if (why.Contains("HCS_E_HYPERV_NOT_INSTALLED") || why.Contains("0x80370102")) throw new Trouble(T("Virtualization is turned off"), T("The emulator needs the processor’s virtualization. Turn it on in the computer’s BIOS or UEFI settings (Intel VT-x or AMD-V), then try again."), why, "retry", "quit");
    if (why.Contains("E_ACCESSDENIED")) throw new Trouble(T("Windows did not allow it"), T("The first time, an antivirus may hold back a program it does not know while it checks it. Wait a minute, then try again."), why, "retry", "quit");
    throw new Trouble(T("The engine could not be installed"), T("This is what Windows says."), why, "retry", "quit");
  }

  /// A new version of the program brings a new engine: it goes over the old one, the console and what it has saved stay.
  async Task UpdateEngine(string id) {
    say(T("Updating the engine"), "", 8);
    var creeping = new Progress(say, 8, 34, 25);
    var r = await Inside("sh -c \"tar -xzf '" + There(Tar) + "' -C / --exclude=./data --exclude=data --exclude=./etc/resolv.conf --exclude=etc/resolv.conf --exclude=./dev --exclude=dev && cat /opt/rx3/ID\"", 300); creeping.Dispose();
    if (r == null || r.Item1 != 0 || r.Item2 != id) throw new Trouble(T("The engine could not be updated"), T("This is what it says."), r == null ? "" : r.Item2, "retry", "quit");
  }

  /// "wsl --install" asks Windows for permission by itself; whoever is using the computer decides.
  public static void InstallWsl() { try { Process.Start(new ProcessStartInfo(Wsl, "--install --no-distribution") { UseShellExecute = true, Verb = "runas" }); } catch { } }
  public async Task RestartEngine() { say(T("Restarting the engine"), "", 3); await Run(Wsl, "--terminate " + Env.Distro, 25); }

  static Task<Tuple<int, string>> Control(string what, double seconds) { return Inside("/opt/rx3/engine/ctl.sh " + what + " " + Env.Port, seconds); }
  /// Windows takes two seconds to say that a port is closed; when it is open it answers at once.
  static async Task<bool> Open(int port) {
    using (var c = new System.Net.Sockets.TcpClient()) { var t = c.ConnectAsync("127.0.0.1", port); var first = await Task.WhenAny(t, Task.Delay(400)); var _ = t.ContinueWith(x => x.Exception); return first == t && !t.IsFaulted; }
  }
  public static Task<bool> Listening() { return Open(Env.Port); }
  static string Tail(int lines) {
    try { using (var f = new FileStream(Env.Log, FileMode.Open, FileAccess.Read, FileShare.ReadWrite)) using (var r = new StreamReader(f, Encoding.UTF8))
      return string.Join("\n", r.ReadToEnd().Split('\n').Select(l => l.TrimEnd()).Where(l => l != "").Reverse().Take(lines).Reverse()); } catch { return ""; }
  }

  public async Task StartEmulator() {
    say(T("Getting the console ready"), "", 36);
    // a free port. If ours is taken by an emulator of ours, the program was closed by force: that one is still good
    for (int first = Env.Port, i = 0; await Open(Env.Port); i++) {
      var r = await Control("token", 15); if (r != null && r.Item1 == 0 && r.Item2 != "") { if (await Get("/api/status") != null) { Running = true; Helpers(r.Item2); return; } await Control("stop", 40); break; }
      if (i == 9) throw new Trouble(T("The emulator cannot start"), T("Other programs are using all its network ports. Close them and try again."), first + "-" + Env.Port, "retry", "quit");
      Env.Port++;
    }
    foreach (var d in new[] { "USB1", "USB2", "Backups" }) Directory.CreateDirectory(Path.Combine(Env.User, d));
    var token = Guid.NewGuid().ToString("N"); var minutes = (int)TimeZoneInfo.Local.GetUtcOffset(DateTime.Now).TotalMinutes;
    // everything into a file, not a pipe: if this program closed all of a sudden the engine would not notice
    var info = new ProcessStartInfo("cmd.exe", "/d /s /c \"\"" + Wsl + "\" -d " + Env.Distro + " -u root -e /opt/rx3/engine/start-wsl.sh > \"" + Env.Log + "\" 2>&1 < NUL\"") { UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = Env.Data };
    var e = info.EnvironmentVariables; e["RX3_USER"] = Env.User; e["RX3_PORT"] = Env.Port.ToString(); e["RX3_PC_TOKEN"] = token; e["RX3_UTC_MINUTES"] = minutes.ToString();
    e["WSLENV"] = string.Join(":", new[] { e["WSLENV"], "RX3_USER/p", "RX3_PORT", "RX3_PC_TOKEN", "RX3_UTC_MINUTES" }.Where(x => !string.IsNullOrEmpty(x)));
    engine = Process.Start(info); Running = true; var from = Stopwatch.StartNew(); Helpers(token);
    while (!await Listening() || await Get("/api/status") == null) {
      if (engine.HasExited) { Running = false; throw new Trouble(T("The console did not start"), T("These are the last lines of the log."), Tail(8), "retry", "log", "quit"); }
      if (from.Elapsed.TotalSeconds > 120) throw new Trouble(T("The console does not answer"), T("Starting is taking too long. These are the last lines of the log."), Tail(8), "retry", "log", "quit");
      say(Tail(40).Contains("player started") ? T("Switching the console on") : T("Getting the console ready"), "", 36 + 54 * (1 - Math.Exp(-from.Elapsed.TotalSeconds / 8))); await Task.Delay(200);
    }
  }

  /// The two that must run on Windows: the PC's USB drives, and the sound straight to the sound card. They end with this program.
  void Helpers(string token) {
    CloseHelpers(); var me = Process.GetCurrentProcess().Id; int mine; lock (helpers) mine = round;
    var drives = "-NoProfile -ExecutionPolicy Bypass -File \"" + Path.Combine(Env.Program, "pc-drives.ps1") + "\" -Port " + Env.Port + " -ParentId " + me + " -Distro " + Env.Distro;
    foreach (var h in new[] { new[] { "powershell.exe", drives }, new[] { Path.Combine(Env.Program, "rx3-sound.exe"), "--port " + Env.Port + " --parent " + me } }) {
      var info = new ProcessStartInfo(h[0], h[1]) { UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = Env.Data }; info.EnvironmentVariables["RX3_PC_TOKEN"] = token;
      // not from here: an antivirus can hold a program back for half a minute while it looks at it, and the window would freeze with it.
      // Without them there are no drives, and the sound comes from the page
      Task.Run(() => { try { var p = Process.Start(info); lock (helpers) if (mine == round) { helpers.Add(p); return; } p.Kill(); } catch { } });
    }
  }
  void CloseHelpers() { lock (helpers) { round++; foreach (var p in helpers) try { if (!p.HasExited) p.Kill(); } catch { } helpers.Clear(); } }

  /// The engine ejects the drives (that is when the last changes are written), then it is stopped. Returns what could not be saved.
  /// It also remembers what was in the ports, and puts it back the next time.
  public async Task<string> Stop() {
    var failed = ""; say(T("Saving to the USB drives"), "", 20);
    var status = await Get("/api/status"); var from = Stopwatch.StartNew();
    if (status != null && !Yes(status, "setup")) await Post("/api/shutdown", new { }); else status = null;
    while (status != null && from.Elapsed.TotalSeconds < 185) {
      await Task.Delay(200); status = await Get("/api/status"); var usb = List(status, "usb");
      if (Text(status, "leaving") == "done") { failed = string.Join("\n", usb.Where(u => Text(u, "state").StartsWith("error: ")).Select(u => "USB " + Text(u, "slot") + ": " + T(Text(u, "state").Substring(7)))); break; }
      var left = usb.Sum(u => { int n; return int.TryParse(Text(u, "unsaved"), out n) ? n : 0; });
      say(null, (left > 0 ? T("Files left:") + " " + left + ". " : "") + T("Do not unplug the drives."), 20 + 45 * (1 - Math.Exp(-from.Elapsed.TotalSeconds / 4)));
    }
    say(T("Switching the console off"), "", 70); await Control("stop", 40);
    for (var i = 0; i < 60 && engine != null && !engine.HasExited; i++) { say(null, null, 72 + i * .4); await Task.Delay(250); }
    CloseHelpers(); Running = false; say(null, null, 100); return failed;
  }
}

/// Moves the bar while something that does not say how far it is goes on.
class Progress : IDisposable {
  readonly System.Threading.Timer timer;
  public Progress(Action<string, string, double> say, double from, double to, double seconds) { var t = Stopwatch.StartNew(); timer = new System.Threading.Timer(_ => say(null, null, from + (to - from) * (1 - Math.Exp(-t.Elapsed.TotalSeconds / seconds))), null, 0, 300); }
  public void Dispose() { timer.Dispose(); }
}

class Shell : Form {
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern bool ShutdownBlockReasonCreate(IntPtr h, string why);
  [DllImport("user32.dll")] static extern bool ShutdownBlockReasonDestroy(IntPtr h);
  [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr h, int what, ref int value, int size);
  readonly Memory memory = Memory.Load(); readonly Machine machine; readonly System.Windows.Forms.Timer pulse = new System.Windows.Forms.Timer { Interval = 2500 };
  readonly JavaScriptSerializer json = new JavaScriptSerializer();
  CoreWebView2Controller host; CoreWebView2 web; string lastStep, title = "", detail = ""; double part;
  bool full, console, closing, finished, asked, working; int misses; Rectangle normal; public static int ShowMessage;
  static string T(string s) { return Words.T(s); }

  public Shell() {
    Text = Env.Product; BackColor = Color.Black; AutoScaleMode = AutoScaleMode.Dpi; MinimumSize = new Size(1000, 640); StartPosition = FormStartPosition.Manual;
    try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); using (var s = Assembly.GetExecutingAssembly().GetManifestResourceStream("app.ico")) if (s != null) Icon = new Icon(s); } catch { }
    var area = Screen.PrimaryScreen.WorkingArea; var b = memory.bounds;
    var r = b != null && b.Length == 4 ? new Rectangle(b[0], b[1], b[2], b[3]) : new Rectangle(area.X + area.Width / 10, area.Y + area.Height / 12, area.Width * 4 / 5, area.Height * 5 / 6);
    if (!Screen.AllScreens.Any(s => s.WorkingArea.IntersectsWith(Rectangle.Inflate(r, -80, -80)))) r = new Rectangle(area.X + 60, area.Y + 60, Math.Max(1000, area.Width - 120), Math.Max(640, area.Height - 120));
    normal = r; Bounds = r; machine = new Machine(Say);
    if (Env.Hidden != "") { ShowInTaskbar = false; Bounds = new Rectangle(-4000, -3000, 1920, 1080); }
    SetFull(!memory.window);                                      // full screen, unless it was closed as a window
    pulse.Tick += async (o, e) => await Pulse();
  }
  protected override bool ShowWithoutActivation { get { return Env.Hidden != ""; } }
  protected override void OnHandleCreated(EventArgs e) { base.OnHandleCreated(e); int on = 1; DwmSetWindowAttribute(Handle, 20, ref on, 4); }      // dark title bar
  protected override void OnResize(EventArgs e) { base.OnResize(e); if (host != null && WindowState != FormWindowState.Minimized) host.Bounds = ClientRectangle; Keep(); }
  protected override void OnMove(EventArgs e) { base.OnMove(e); if (host != null) host.NotifyParentWindowPositionChanged(); Keep(); }
  protected override void OnActivated(EventArgs e) { base.OnActivated(e); if (host != null) try { host.MoveFocus(CoreWebView2MoveFocusReason.Programmatic); } catch { } }
  void Keep() { if (!full && Env.Hidden == "" && IsHandleCreated && Visible && WindowState == FormWindowState.Normal) { normal = Bounds; memory.bounds = new[] { Left, Top, Width, Height }; } }

  void SetFull(bool on) {
    if (on == full) return; full = on; memory.window = !on;
    if (Env.Hidden == "") {
      if (on) { var s = Screen.FromRectangle(normal).Bounds; WindowState = FormWindowState.Normal; FormBorderStyle = FormBorderStyle.None; Bounds = s; }
      else { var r = normal; FormBorderStyle = FormBorderStyle.Sizable; Bounds = r; }      // changing the border goes through OnResize, which would change "normal"
    }
    Tell(new { app = "full", on });
  }
  void Tell(object message) { if (web != null) try { web.PostWebMessageAsJson(json.Serialize(message)); } catch { } }
  void Say(string t, string d, double p) {
    if (InvokeRequired) { try { BeginInvoke((Action)(() => Say(t, d, p))); } catch { } return; }
    title = t ?? title; detail = d ?? (t != null ? "" : detail); part = p; lastStep = json.Serialize(new { step = title, detail, part }); if (web != null && !console) try { web.PostWebMessageAsJson(lastStep); } catch { }
  }
  static readonly Dictionary<string, string> Labels = new Dictionary<string, string> { { "engine", "Restart the engine" }, { "wsl", "Install WSL" }, { "retry", "Try again" }, { "log", "Open the log" }, { "quit", "Close" } };
  void ShowTrouble(Trouble t) {
    Page(); lastStep = json.Serialize(new { trouble = t.Title, text = t.Message, log = t.Log, buttons = t.Buttons.Select(id => new { id, label = T(Labels[id]) }) }); try { web.PostWebMessageAsJson(lastStep); } catch { }
    try { File.AppendAllText(Env.Log, "\r\n[" + DateTime.Now.ToString("s") + "] " + t.Title + " " + t.Message + "\r\n" + t.Log + "\r\n"); } catch { }
  }
  void Page() { if (!console && web.Source.StartsWith("about:")) return; console = false; web.NavigateToString(Resource("start.html").Replace("<!--icon-->", Resource("icon.svg"))); }
  static string Resource(string name) { using (var s = Assembly.GetExecutingAssembly().GetManifestResourceStream(name)) return s == null ? "" : new StreamReader(s, Encoding.UTF8).ReadToEnd(); }

  protected override async void OnShown(EventArgs e) {
    base.OnShown(e);
    try {
      // the sound starts by itself and the console does not slow down when another window covers it
      var args = "--autoplay-policy=no-user-gesture-required --disable-background-timer-throttling --disable-renderer-backgrounding --disable-backgrounding-occluded-windows" + (Env.Debug != "" ? " --remote-debugging-port=" + Env.Debug : "");
      var env = await CoreWebView2Environment.CreateAsync(null, Path.Combine(Env.Data, "page"), new CoreWebView2EnvironmentOptions(args));
      host = await env.CreateCoreWebView2ControllerAsync(Handle); web = host.CoreWebView2; host.DefaultBackgroundColor = Color.Black; host.Bounds = ClientRectangle;
    } catch (Exception x) { MessageBox.Show(this, T("The window cannot open: “Microsoft Edge WebView2 Runtime” is missing. It is part of Windows 11; for Windows 10 it is on Microsoft’s site:") + "\nhttps://go.microsoft.com/fwlink/p/?LinkId=2124703\n\n" + x.Message, Text, MessageBoxButtons.OK, MessageBoxIcon.Error); finished = true; Close(); return; }
    var o = web.Settings; o.AreDefaultContextMenusEnabled = false; o.IsStatusBarEnabled = false; o.IsZoomControlEnabled = false; o.AreBrowserAcceleratorKeysEnabled = false; o.AreDevToolsEnabled = Env.Debug != ""; o.IsSwipeNavigationEnabled = false;
    host.AcceleratorKeyPressed += (s, k) => {
      bool down = k.KeyEventKind == CoreWebView2KeyEventKind.KeyDown || k.KeyEventKind == CoreWebView2KeyEventKind.SystemKeyDown; if (!down) return;
      if (k.VirtualKey == 0x7A) { k.Handled = true; if (k.PhysicalKeyStatus.WasKeyDown == 0) BeginInvoke((Action)(() => SetFull(!full))); }      // F11
      else if (k.VirtualKey == 0x73 && k.KeyEventKind == CoreWebView2KeyEventKind.SystemKeyDown) { k.Handled = true; BeginInvoke((Action)Close); }        // Alt+F4
    };
    web.NewWindowRequested += (s, n) => { n.Handled = true; if (n.Uri.StartsWith("https://")) Process.Start(new ProcessStartInfo(n.Uri) { UseShellExecute = true }); };
    web.NavigationStarting += (s, n) => { if (!n.Uri.StartsWith(Env.Url + "/") && !n.Uri.StartsWith("about:") && !n.Uri.StartsWith("data:")) n.Cancel = true; };
    web.NavigationCompleted += (s, n) => { if (console) Tell(new { app = "full", on = full }); else if (lastStep != null) web.PostWebMessageAsJson(lastStep); };
    web.ProcessFailed += (s, f) => { if (f.ProcessFailedKind != CoreWebView2ProcessFailedKind.BrowserProcessExited) BeginInvoke((Action)(() => { try { web.Reload(); } catch { } })); };
    web.WebMessageReceived += OnPageMessage;
    console = true; Page(); pulse.Start(); await StartUp(false);
  }

  async Task StartUp(bool restartEngine) {
    if (working || closing) return; working = true;
    try {
      Page(); if (restartEngine) await machine.RestartEngine();
      await machine.StartEngine(restartEngine); if (closing) return; await machine.StartEmulator(); if (closing) return;
      Say(null, "", 100); console = true; misses = 0; web.Navigate(Env.Url + "/"); host.MoveFocus(CoreWebView2MoveFocusReason.Programmatic);
    } catch (Trouble t) { if (!closing) ShowTrouble(t); }
    catch (Exception x) { if (!closing) ShowTrouble(new Trouble(T("Something went wrong"), x.Message, x.ToString(), "retry", "quit")); }
    finally { working = false; }
  }

  /// Every two and a half seconds: notices if the emulator has stopped by itself.
  async Task Pulse() {
    if (!console || closing || working) return; var s = await Machine.Get("/api/status"); if (!console || closing || working) return;
    if (s != null) { misses = 0; return; }
    misses += await Machine.Listening() ? 1 : 2; if (misses < 6 || !console || closing || working) return;      // closed port = nobody is there any more
    ShowTrouble(new Trouble(T("The emulator has stopped"), T("The console no longer answers. Start it again: the same drives will be in its ports."), "", "retry", "log", "quit"));
  }

  void OnPageMessage(object sender, CoreWebView2WebMessageReceivedEventArgs e) {
    if (!e.Source.StartsWith(Env.Url + "/") && !e.Source.StartsWith("about:") && !e.Source.StartsWith("data:")) return;
    string what; try { what = e.TryGetWebMessageAsString(); } catch { return; }
    if (what == "full") SetFull(!full); else if (what == "close") Close(); else if (what == "stay") asked = false; else if (what == "leave") { asked = true; EndAll(); }
    else if (what == "retry") { var _ = StartUp(false); } else if (what == "engine") { var _ = StartUp(true); } else if (what == "wsl") Machine.InstallWsl(); else if (what == "quit") { if (machine.Running) EndAll(); else { finished = true; Close(); } }
    else if (what == "log") try { Process.Start(new ProcessStartInfo("notepad.exe", "\"" + Env.Log + "\"")); } catch { }
  }

  // ---- closing
  protected override async void OnFormClosing(FormClosingEventArgs e) {
    base.OnFormClosing(e); memory.Save(); if (finished) return;
    bool windows = e.CloseReason == CloseReason.WindowsShutDown; e.Cancel = true;
    if (closing) return;
    if (windows) { ShutdownBlockReasonCreate(Handle, T("Saving to the USB drives and switching the console off")); EndAll(true); return; }
    if (!console) { if (machine.Running) EndAll(); else { closing = finished = true; BeginInvoke((Action)Close); } return; }
    if (asked) return;                                            // the question is already on the screen
    // the page knows whether a track is playing or being recorded, and then it asks; if it does not answer, the question comes from here
    asked = true; var answer = "";
    try { var ask = web.ExecuteScriptAsync("window.rx3Leave ? rx3Leave(true) : 'no'"); if (await Task.WhenAny(ask, Task.Delay(1500)) == ask) answer = ask.Result; } catch { }
    if (answer == "\"ask\"" || closing) return;
    if (answer == "\"go\"" || MessageBox.Show(this, T("Close the emulator?"), Text, MessageBoxButtons.OKCancel, MessageBoxIcon.Question) == DialogResult.OK) EndAll(); else asked = false;
  }
  async void EndAll(bool windows = false) {
    if (closing) return; closing = true;
    try {
      if (machine.Running) {
        if (Env.Hidden == "" && WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Normal;
        lastStep = null; Page(); var failed = await machine.Stop();
        if (failed != "" && !windows) { ShowTrouble(new Trouble(T("Not everything reached the USB drive"), T("What is missing stays in the emulator, which tries again the next time you insert the drive."), failed, "quit")); return; }
      }
    } catch { }
    ShutdownBlockReasonDestroy(Handle); finished = true; Close();
  }
  protected override void WndProc(ref Message m) {
    if (m.Msg == ShowMessage && ShowMessage != 0) { if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Normal; Activate(); BringToFront(); }
    base.WndProc(ref m);
  }
}

/// The program is written in English; this translates it. For another language add a dictionary, as in bridge/i18n.js for the pages.
static class Words {
  static readonly Dictionary<string, Dictionary<string, string>> All = new Dictionary<string, Dictionary<string, string>> { { "it", new Dictionary<string, string> {
    { "Starting the engine", "Avvio il motore" }, { "The engine does not answer", "Il motore non risponde" }, { "It has been restarted, but it still does not answer. Restart the computer and try again.", "L’ho riavviato, ma continua a non rispondere. Riavvia il computer e riprova." },
    { "Restarting it is usually enough. It takes a few seconds and does not affect other programs.", "Di solito basta riavviarlo: ci vogliono pochi secondi e gli altri programmi non se ne accorgono." },
    { "The installation is not complete", "L’installazione non è completa" }, { "Install the emulator again: a file is missing.", "Installa di nuovo l’emulatore: manca un file." },
    { "Windows needs one more component", "A Windows manca un componente" }, { "The emulator runs on Windows Subsystem for Linux (WSL), which is part of Windows but is not turned on. Install it, restart the computer and open the emulator again.", "L’emulatore gira sul Sottosistema Windows per Linux (WSL), che fa parte di Windows ma non è attivo. Installalo, riavvia il computer e riapri l’emulatore." },
    { "Restart the computer", "Riavvia il computer" }, { "Windows Subsystem for Linux (WSL), which the emulator runs on, has just been installed. It starts working after a restart.", "Il Sottosistema Windows per Linux (WSL), su cui gira l’emulatore, è appena stato installato. Comincia a funzionare dopo un riavvio." },
    { "Installing the engine", "Installo il motore" }, { "Only the first time. It takes about a minute.", "Solo la prima volta. Ci vuole circa un minuto." }, { "Virtualization is turned off", "La virtualizzazione è spenta" },
    { "The emulator needs the processor’s virtualization. Turn it on in the computer’s BIOS or UEFI settings (Intel VT-x or AMD-V), then try again.", "L’emulatore ha bisogno della virtualizzazione del processore. Accendila nelle impostazioni BIOS o UEFI del computer (Intel VT-x o AMD-V), poi riprova." },
    { "Windows did not allow it", "Windows non l’ha permesso" }, { "The first time, an antivirus may hold back a program it does not know while it checks it. Wait a minute, then try again.", "La prima volta un antivirus può trattenere un programma che non conosce mentre lo controlla. Aspetta un minuto, poi riprova." },
    { "The engine could not be installed", "Il motore non si è installato" }, { "This is what Windows says.", "Qui sotto la risposta di Windows." }, { "Updating the engine", "Aggiorno il motore" }, { "The engine could not be updated", "Il motore non si è aggiornato" }, { "This is what it says.", "Qui sotto la sua risposta." }, { "Restarting the engine", "Riavvio il motore" },
    { "Getting the console ready", "Preparo la console" }, { "The emulator cannot start", "L’emulatore non può partire" }, { "Other programs are using all its network ports. Close them and try again.", "Altri programmi stanno usando tutte le sue porte di rete. Chiudili e riprova." }, { "Switching the console on", "Accendo la console" },
    { "The console did not start", "La console non è partita" }, { "These are the last lines of the log.", "Qui sotto le ultime righe del registro." }, { "The console does not answer", "La console non risponde" }, { "Starting is taking too long. These are the last lines of the log.", "L’avvio sta durando troppo. Qui sotto le ultime righe del registro." },
    { "Saving to the USB drives", "Salvo sulle chiavette" }, { "Files left:", "File da salvare:" }, { "Do not unplug the drives.", "Non staccare le chiavette." }, { "Switching the console off", "Spengo la console" }, { "Something went wrong", "Qualcosa è andato storto" },
    { "Restart the engine", "Riavvia il motore" }, { "Install WSL", "Installa WSL" }, { "Try again", "Riprova" }, { "Open the log", "Apri il registro" }, { "Close", "Chiudi" }, { "Close the emulator?", "Chiudere l’emulatore?" },
    { "The window cannot open: “Microsoft Edge WebView2 Runtime” is missing. It is part of Windows 11; for Windows 10 it is on Microsoft’s site:", "La finestra non si apre: manca «Microsoft Edge WebView2 Runtime». Fa parte di Windows 11; per Windows 10 è sul sito di Microsoft:" },
    { "The emulator has stopped", "L’emulatore si è spento" }, { "The console no longer answers. Start it again: the same drives will be in its ports.", "La console non risponde più. Riaccendila: ritrovi le stesse USB inserite." }, { "Saving to the USB drives and switching the console off", "Salvo sulle chiavette e spengo la console" },
    { "unplugged before everything was saved. Insert it again to finish", "tolta prima di finire di salvare. Reinseriscila e finisco" },
    { "Not everything reached the USB drive", "Non tutto è arrivato sulla chiavetta" }, { "What is missing stays in the emulator, which tries again the next time you insert the drive.", "Quello che manca resta nell’emulatore, che ci riprova da solo la prossima volta che la inserisci." },
  } } };
  static readonly Dictionary<string, string> Mine = All.ContainsKey(CultureInfo.CurrentUICulture.TwoLetterISOLanguageName) ? All[CultureInfo.CurrentUICulture.TwoLetterISOLanguageName] : new Dictionary<string, string>();
  public static string T(string s) { string t; return Mine.TryGetValue(s, out t) ? t : s; }
}

static class Program {
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int RegisterWindowMessage(string name);
  [DllImport("user32.dll")] static extern bool PostMessage(IntPtr h, int m, IntPtr w, IntPtr l);
  [DllImport("user32.dll")] static extern bool AllowSetForegroundWindow(int pid);
  [STAThread] static void Main() {
    bool first; var key = "XDJ-RX3-Emulator-" + Env.Distro;
    using (var one = new Mutex(true, "Local\\" + key, out first)) {
      Shell.ShowMessage = RegisterWindowMessage(key);
      if (!first) { AllowSetForegroundWindow(-1); PostMessage((IntPtr)0xFFFF, Shell.ShowMessage, IntPtr.Zero, IntPtr.Zero); return; }      // already open: bring that window to the front
      Directory.CreateDirectory(Env.Data); Application.EnableVisualStyles(); Application.SetCompatibleTextRenderingDefault(false); Application.Run(new Shell());
      GC.KeepAlive(one);
    }
  }
}
