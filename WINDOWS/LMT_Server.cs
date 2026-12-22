using System;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Security.Principal;
using System.ServiceProcess;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Win32;

internal static class Program
{
    internal const string ServiceName = "LMTServerRC6";
    internal static readonly string Package = AppDomain.CurrentDomain.BaseDirectory;
    internal static readonly string Install = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "LMT Server RC6");
    internal static readonly string Data = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData), "LMT-Server-RC6");
    internal static string InstalledExe { get { return Path.Combine(Install, "LMT_Server.exe"); } }

    internal static string Release
    {
        get
        {
            string path = Path.Combine(Package, "RELEASE_MANIFEST.json");
            if (!File.Exists(path)) return "sviluppo";
            var match = System.Text.RegularExpressions.Regex.Match(File.ReadAllText(path),
                @"""version""\s*:\s*""(\d+\.\d+\.\d+)(?:rc(\d+)(?:\.post(\d+))?)?""");
            if (!match.Success) return "versione da verificare";
            return match.Groups[1].Value + (match.Groups[2].Success ? " RC" + match.Groups[2].Value : "") +
                (match.Groups[3].Success ? "." + match.Groups[3].Value : "");
        }
    }

    [STAThread]
    internal static int Main(string[] args)
    {
        if (args.Length != 0 && args[0] == "--service")
        {
            if (!String.Equals(Application.ExecutablePath, InstalledExe, StringComparison.OrdinalIgnoreCase)) return 2;
            ServiceBase.Run(new LmtService());
            return 0;
        }
        try
        {
            if (args.Length != 0 && args[0] == "--setup")
            {
                Setup(args[1], args[2], args[3]);
                return 0;
            }
            if (args.Length == 1 && args[0] == "--verifica-finestra")
            {
                Application.EnableVisualStyles();
                using (var window = new ConsoleWindow()) return window.VerifyControls() ? 0 : 1;
            }
            if (args.Length >= 3 && args[0] == "--collaudo-locale")
            {
                // Manual process for a private isolated package. SCM is never modified here.
                string root = Path.GetFullPath(args[1]);
                if (!root.StartsWith(Package, StringComparison.OrdinalIgnoreCase) || root == Package.TrimEnd(Path.DirectorySeparatorChar))
                    throw new InvalidOperationException("Usa una nuova cartella dati dentro la copia di collaudo.");
                if (args[2] == "arresta") { RequestStop(root); return 0; }
                return CallPython(Package, root, args.Skip(2).ToArray()).Exit;
            }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new ConsoleWindow());
            return 0;
        }
        catch (Exception error)
        {
            if (args.Length != 0 && args[0] == "--collaudo-locale") return 2;
            MessageBox.Show(error.Message, "LMT Server " + Release, MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }

    // CommandLineToArgvW-compatible quoting, including trailing slashes.
    internal static string Argument(string value)
    {
        var buffer = new System.Text.StringBuilder("\"");
        int slashes = 0;
        foreach (char character in value)
        {
            if (character == '\\') { slashes++; continue; }
            if (character == '"') { buffer.Append('\\', slashes * 2 + 1); }
            else { buffer.Append('\\', slashes); }
            buffer.Append(character);
            slashes = 0;
        }
        return buffer.Append('\\', slashes * 2).Append('"').ToString();
    }

    internal sealed class Result
    {
        internal int Exit;
        internal string Output;
    }

    internal static Result Execute(string executable, string directory, params string[] arguments)
    {
        using (var process = new Process())
        {
            process.StartInfo = new ProcessStartInfo(executable, String.Join(" ", arguments.Select(Argument)))
            {
                WorkingDirectory = directory, UseShellExecute = false, CreateNoWindow = true,
                RedirectStandardOutput = true, RedirectStandardError = true,
                StandardOutputEncoding = System.Text.Encoding.UTF8, StandardErrorEncoding = System.Text.Encoding.UTF8
            };
            process.Start();
            var stdout = process.StandardOutput.ReadToEndAsync();
            var stderr = process.StandardError.ReadToEndAsync();
            process.WaitForExit();
            return new Result { Exit = process.ExitCode, Output = (stdout.Result + stderr.Result).Trim() };
        }
    }

    internal static Result CallPython(string package, string root, params string[] arguments)
    {
        return Execute(Path.Combine(package, "Python", "python.exe"), package,
            new[] { "-I", "-X", "utf8", Path.Combine(package, "scripts", "windows_server.py"), "--root", root }.Concat(arguments).ToArray());
    }

    internal static Result Windows(string executable, params string[] arguments)
    {
        return Execute(Path.Combine(Environment.SystemDirectory, executable), Environment.SystemDirectory, arguments);
    }

    internal static void Require(Result result)
    {
        if (result.Exit != 0) throw new InvalidOperationException(result.Output.Length > 0 ? result.Output : "Operazione fallita. Controlla i log locali.");
    }

    internal static bool OwnedService()
    {
        using (var key = Registry.LocalMachine.OpenSubKey(@"SYSTEM\CurrentControlSet\Services\" + ServiceName))
        {
            if (key == null) return false;
            string value = key.GetValue("ImagePath") as string;
            if (!String.Equals(value, Argument(InstalledExe) + " --service", StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("Il nome del servizio è già usato da un altro eseguibile.");
            return true;
        }
    }

    private static void Setup(string name, string url, string sid)
    {
        if (!Environment.Is64BitOperatingSystem || !new WindowsPrincipal(WindowsIdentity.GetCurrent()).IsInRole(WindowsBuiltInRole.Administrator))
            throw new InvalidOperationException("Il setup richiede Windows x64 e autorizzazione di amministratore.");
        if (OwnedService() || Directory.Exists(Install) || Directory.Exists(Data))
            throw new InvalidOperationException("Esiste già un'installazione o una configurazione. Usa diagnostica e backup.");
        var user = new SecurityIdentifier(sid);
        // Check the source archive before the privileged copy. The external SHA256 authenticates the ZIP.
        string validation = Path.Combine(Package, "scripts", "windows_server.py");
        if (!File.Exists(validation)) throw new IOException("Estrai l'intera confezione prima di avviare.");
        Require(CallPython(Package, Path.Combine(Path.GetTempPath(), "lmt-rc6-verify-" + Guid.NewGuid().ToString("N")), "verify"));
        string postgres = Path.Combine(Package, "PostgreSQL", "bin", "postgres.exe");
        if (Execute(postgres, Package, "--version").Exit != 0)
        {
            string redistributable = Path.Combine(Package, "VC_redist.x64.exe");
            if (!File.Exists(redistributable))
                throw new InvalidOperationException("Runtime Visual C++ x64 non disponibile. Installa il ridistribuibile Microsoft prima del setup.");
            var shell = Path.Combine(Environment.SystemDirectory, @"WindowsPowerShell\v1.0\powershell.exe");
            Require(Execute(shell, Package, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", Path.Combine(Package, "WINDOWS", "INSTALLA_RUNTIME.ps1"), redistributable));
            Require(Execute(postgres, Package, "--version"));
        }
        Require(CallPython(Package, Path.Combine(Path.GetTempPath(), "lmt-rc6-copy-" + Guid.NewGuid().ToString("N")),
            "verify", "--install-destination", Install));
        Directory.CreateDirectory(Data);
        Require(Windows("icacls.exe", Data, "/inheritance:r", "/grant:r", "*S-1-5-18:(OI)(CI)F",
            "*S-1-5-32-544:(OI)(CI)F", "*S-1-5-19:(OI)(CI)M", "*" + user.Value + ":(OI)(CI)M"));
        Require(CallPython(Install, Data, "configure", "--name", name, "--url", url));
        Require(Windows("sc.exe", "create", ServiceName, "binPath=", Argument(InstalledExe) + " --service",
            "start=", "auto", "obj=", "NT AUTHORITY\\LocalService", "DisplayName=", "LMT Server RC6"));
        ServiceRecovery.Configure(ServiceName);
        Require(Windows("sc.exe", "sdset", ServiceName,
            "D:(A;;CCDCLCSWRPWPDTLOCRSDRCWDWO;;;SY)(A;;CCDCLCSWRPWPDTLOCRSDRCWDWO;;;BA)(A;;CCLCSWRPWPLOCRRC;;;" + user.Value + ")"));
        Require(Windows("sc.exe", "start", ServiceName));
    }

    internal static void RequestStop(string root)
    {
        File.WriteAllText(Path.Combine(root, "stop.request"), "arresto\n");
    }
}

internal static class ServiceRecovery
{
    [StructLayout(LayoutKind.Sequential)]
    private struct FailureActions
    {
        internal int ResetSeconds;
        internal IntPtr RebootMessage;
        internal IntPtr Command;
        internal int Count;
        internal IntPtr Actions;
    }

    [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern IntPtr OpenSCManager(string machine, string database, uint access);
    [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern IntPtr OpenService(IntPtr manager, string name, uint access);
    [DllImport("advapi32.dll", EntryPoint = "ChangeServiceConfig2W", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool SetActions(IntPtr service, int level, ref FailureActions actions);
    [DllImport("advapi32.dll", EntryPoint = "ChangeServiceConfig2W", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool SetFailureFlag(IntPtr service, int level, ref int enabled);
    [DllImport("advapi32.dll")]
    private static extern bool CloseServiceHandle(IntPtr handle);

    internal static void Configure(string name)
    {
        IntPtr manager = OpenSCManager(null, null, 0x01);
        if (manager == IntPtr.Zero) throw new Win32Exception();
        IntPtr service = IntPtr.Zero;
        IntPtr actions = IntPtr.Zero;
        try
        {
            service = OpenService(manager, name, 0x02 | 0x10);
            if (service == IntPtr.Zero) throw new Win32Exception();
            // SC_ACTION: restart after 15s, restart after 60s, then no action.
            int[] values = { 1, 15000, 1, 60000, 0, 0 };
            actions = Marshal.AllocHGlobal(values.Length * sizeof(int));
            Marshal.Copy(values, 0, actions, values.Length);
            var recovery = new FailureActions { ResetSeconds = 86400, Count = 3, Actions = actions };
            int enabled = 1;
            if (!SetActions(service, 2, ref recovery) || !SetFailureFlag(service, 4, ref enabled))
                throw new Win32Exception();
        }
        finally
        {
            if (actions != IntPtr.Zero) Marshal.FreeHGlobal(actions);
            if (service != IntPtr.Zero) CloseServiceHandle(service);
            CloseServiceHandle(manager);
        }
    }
}

internal sealed class LmtService : ServiceBase
{
    private Thread worker;
    private volatile bool stopping;

    internal LmtService() { ServiceName = Program.ServiceName; CanStop = true; CanShutdown = true; AutoLog = false; }

    protected override void OnStart(string[] args)
    {
        worker = new Thread(() =>
        {
            try { Program.CallPython(Program.Install, Program.Data, "serve"); }
            finally { if (!stopping) Environment.Exit(1); }
        }) { IsBackground = true };
        worker.Start();
    }

    protected override void OnStop()
    {
        stopping = true;
        RequestAdditionalTime(90000);
        Program.RequestStop(Program.Data);
        if (!worker.Join(85000)) throw new InvalidOperationException("Arresto ancora in corso. Controlla i log.");
    }

    protected override void OnShutdown()
    {
        stopping = true;
        Program.RequestStop(Program.Data);
        worker.Join(25000);
    }
}

internal sealed class ConsoleWindow : Form
{
    private readonly TextBox details = new TextBox { Multiline = true, ReadOnly = true, ScrollBars = ScrollBars.Vertical, Dock = DockStyle.Fill };
    private readonly FlowLayoutPanel actions = new FlowLayoutPanel { Dock = DockStyle.Top, AutoSize = true, Padding = new Padding(6) };
    private readonly string root = Program.Data;
    private readonly System.Windows.Forms.Timer refresh = new System.Windows.Forms.Timer { Interval = 6000 };
    private readonly ProgressBar progress = new ProgressBar { Dock = DockStyle.Top, Style = ProgressBarStyle.Marquee, Visible = false };

    internal ConsoleWindow()
    {
        Text = "LMT Server " + Program.Release + " · Gestione";
        Width = 850; Height = 560; MinimumSize = new Size(480, 420);
        Font = new Font("Segoe UI", 11);
        Controls.Add(details);
        Controls.Add(progress);
        Controls.Add(actions);
        Add("Prima configurazione", Setup);
        Add("Avvia", () => ChangeService(true));
        Add("Arresta", () => ChangeService(false));
        Add("Riavvia", () => { ChangeService(false); ChangeService(true); });
        Add("Apri sito", OpenSite);
        Add("Accesso remoto", RemoteAccess);
        Add("Stato e diagnostica", Status);
        Add("Apri log", () => Open(Path.Combine(root, "logs")));
        Add("Esporta diagnosi", ExportDiagnostics);
        Add("Backup", Backup);
        Add("Verifica ripristino", Restore);
        Add("Aggiornamento", () => Open(Path.Combine(Program.Package, "WINDOWS",
            String.Equals(Program.Package.TrimEnd(Path.DirectorySeparatorChar), Program.Install, StringComparison.OrdinalIgnoreCase)
            ? "GUIDA_SERVER_RC8_1.md" : "AGGIORNA_RC8_1.cmd")));
        Add("Credenziali iniziali", () => Open(Path.Combine(root, "PRIMO_ACCESSO.json")));
        Shown += async (sender, args) => { await Run(Status); refresh.Start(); };
        refresh.Tick += async (sender, args) => { if (actions.Enabled) await Run(Status); };
        FormClosed += (sender, args) => refresh.Dispose();
    }

    internal bool VerifyControls()
    {
        return Handle != IntPtr.Zero && actions.Controls.Count == 13 && Text == "LMT Server " + Program.Release + " · Gestione";
    }

    private void Add(string label, Action operation)
    {
        var button = new Button { AutoSize = true, MinimumSize = new Size(115, 44), Text = label };
        button.Click += async (sender, args) => await Run(operation);
        actions.Controls.Add(button);
    }

    private async Task Run(Action action)
    {
        actions.Enabled = false;
        try { await Task.Run(action); }
        catch (Exception error) { details.Text = error.Message + "\r\nLog: " + Path.Combine(root, "logs"); }
        finally { actions.Enabled = true; }
    }

    private void Display(string text) { Invoke((Action)(() => details.Text = text)); }

    private void Setup()
    {
        if (Program.OwnedService()) { Status(); return; }
        string name = "", url = "";
        DialogResult answer = (DialogResult)Invoke((Func<DialogResult>)(() =>
        {
            using (var dialog = new Form { Text = "Prima configurazione di LMT", Width = 520, Height = 245, StartPosition = FormStartPosition.CenterParent })
            {
                var fields = new FlowLayoutPanel { Dock = DockStyle.Fill, FlowDirection = FlowDirection.TopDown, Padding = new Padding(12) };
                var title = new TextBox { Width = 465 };
                var site = new TextBox { Width = 465, Text = "https://localhost:8768", ReadOnly = true };
                var accept = new Button { Text = "Installa il servizio", DialogResult = DialogResult.OK, AutoSize = true };
                fields.Controls.AddRange(new Control[] { new Label { Text = "Nome della congregazione", AutoSize = true }, title,
                    new Label { Text = "URL HTTPS locale. Per il dominio usa Accesso remoto dopo l’installazione.", AutoSize = true }, site, accept });
                dialog.Controls.Add(fields); dialog.AcceptButton = accept;
                var result = dialog.ShowDialog(this); name = title.Text.Trim(); url = site.Text.Trim(); return result;
            }
        }));
        if (answer != DialogResult.OK) return;
        if (name.Length == 0) throw new InvalidOperationException("Indica il nome della congregazione.");
        var arguments = new[] { "--setup", name, url, WindowsIdentity.GetCurrent().User.Value };
        using (var child = Process.Start(new ProcessStartInfo(Application.ExecutablePath, String.Join(" ", arguments.Select(Program.Argument)))
        { UseShellExecute = true, Verb = "runas" }))
        {
            child.WaitForExit();
            if (child.ExitCode != 0) throw new InvalidOperationException("Configurazione iniziale non completata.");
        }
        Status();
    }

    private void ChangeService(bool start)
    {
        if (!Program.OwnedService()) throw new InvalidOperationException("Completa la prima configurazione.");
        using (var controller = new ServiceController(Program.ServiceName))
        {
            var goal = start ? ServiceControllerStatus.Running : ServiceControllerStatus.Stopped;
            if (controller.Status == goal) { Status(); return; }
            if (start && controller.Status == ServiceControllerStatus.Stopped) controller.Start();
            if (!start && controller.Status == ServiceControllerStatus.Running) controller.Stop();
            controller.WaitForStatus(goal, TimeSpan.FromSeconds(90));
        }
        Status();
    }

    private void Status()
    {
        if (!Program.OwnedService()) { Display("LMT " + Program.Release + "\r\nServizio da configurare.\r\nApri Prima configurazione per installare la copia privata."); return; }
        using (var controller = new ServiceController(Program.ServiceName))
        {
            var report = Program.CallPython(Program.Install, root, "diagnose");
            string output = report.Output;
            if (output.Contains("_occupata"))
            {
                var owners = Program.Windows("netstat.exe", "-ano", "-p", "tcp").Output.Split('\n');
                var relevant = owners.Where(line => line.Contains("127.0.0.1:8768 ") || line.Contains("0.0.0.0:8768 ") ||
                    line.Contains("127.0.0.1:55446 ") || line.Contains("0.0.0.0:55446 "));
                output += "\r\nListener e PID:\r\n" + String.Join("\r\n", relevant);
            }
            var state = controller.Status;
            var ready = output.Contains("healthcheck: ok") && output.Contains("fase: Pronto");
            string label = state == ServiceControllerStatus.Running ? "Avviato" :
                state == ServiceControllerStatus.Stopped ? "Arrestato" : "In transizione";
            Invoke((Action)(() => progress.Visible = state == ServiceControllerStatus.StartPending || state == ServiceControllerStatus.StopPending ||
                (state == ServiceControllerStatus.Running && output.Contains("healthcheck: In attesa"))));
            Display("Servizio Windows: " + label + "\r\n" + (ready ? "Applicazione pronta\r\n" : "") + output);
        }
    }

    private void OpenSite()
    {
        if (!Program.OwnedService()) throw new InvalidOperationException("Completa la prima configurazione.");
        var report = Program.CallPython(Program.Install, root, "diagnose");
        Program.Require(report);
        string line = report.Output.Split('\n').FirstOrDefault(value => value.StartsWith("url: "));
        Uri address;
        if (line == null || !Uri.TryCreate(line.Substring(5).Trim(), UriKind.Absolute, out address) || address.Scheme != "https")
            throw new InvalidOperationException("URL HTTPS non valido.");
        Open(address.AbsoluteUri);
    }

    private void RemoteAccess()
    {
        if (!Program.OwnedService()) throw new InvalidOperationException("Completa la prima configurazione.");
        using (var controller = new ServiceController(Program.ServiceName))
            if (controller.Status != ServiceControllerStatus.Stopped)
                throw new InvalidOperationException("Arresta LMT prima di salvare l’accesso remoto.");
        var keys = new[] { "PUBLIC_BASE_URL", "PUBLIC_HOSTS", "PRIVATE_HOSTS", "PIN_PRIVATE_NETWORKS", "TRUSTED_PROXY_IPS" };
        var options = new[] { "--url", "--public-hosts", "--private-hosts", "--private-networks", "--trusted-proxy-ips" };
        var labels = new[] { "URL pubblico HTTPS (facoltativo per l’accesso solo privato)",
            "Hostname pubblici separati da virgola", "Hostname privati separati da virgola",
            "Reti dei client autorizzate al PIN, in CIDR (facoltative)",
            "IP esatti dei proxy fidati (es. 127.0.0.1 per un proxy locale)" };
        string path = Path.Combine(root, "remote.json");
        string saved = File.Exists(path) ? File.ReadAllText(path) : "";
        var parameters = new System.Collections.Generic.List<string> { "configure-remote" };
        var answer = (DialogResult)Invoke((Func<DialogResult>)(() =>
        {
            using (var dialog = new Form { Text = "Accesso remoto HTTPS", Width = 620, Height = 470, StartPosition = FormStartPosition.CenterParent })
            {
                var fields = new FlowLayoutPanel { Dock = DockStyle.Fill, FlowDirection = FlowDirection.TopDown, Padding = new Padding(12), WrapContents = false, AutoScroll = true };
                var entries = new TextBox[keys.Length];
                for (int i = 0; i < keys.Length; i++)
                {
                    var match = System.Text.RegularExpressions.Regex.Match(saved, "\"" + keys[i] + "\"\\s*:\\s*\"([^\"]*)\"");
                    var label = new Label { Text = labels[i], AutoSize = true, TabIndex = i * 2 };
                    entries[i] = new TextBox { Width = 550, Text = match.Success ? match.Groups[1].Value :
                        (i == keys.Length - 1 ? "127.0.0.1" : ""), TabIndex = i * 2 + 1 };
                    fields.Controls.AddRange(new Control[] { label, entries[i] });
                }
                fields.Controls.Add(new Label { Text = "Il proxy deve essere già predisposto. Il PIN richiede un ingresso privato distinto.",
                    AutoSize = true, MaximumSize = new Size(550, 0) });
                var accept = new Button { Text = "Salva configurazione", DialogResult = DialogResult.OK, AutoSize = true };
                fields.Controls.Add(accept);
                dialog.Controls.Add(fields); dialog.AcceptButton = accept;
                var result = dialog.ShowDialog(this);
                if (result == DialogResult.OK)
                    for (int i = 0; i < entries.Length; i++)
                    {
                        parameters.Add(options[i]);
                        parameters.Add(entries[i].Text.Trim());
                    }
                return result;
            }
        }));
        if (answer != DialogResult.OK) return;
        var report = Program.CallPython(Program.Install, root, parameters.ToArray());
        Program.Require(report);
        Display(report.Output + "\r\nAvvia LMT e verifica il dominio dal browser.");
    }

    private static void Open(string target) { Process.Start(new ProcessStartInfo(target) { UseShellExecute = true }); }

    private void ExportDiagnostics()
    {
        Status();
        Invoke((Action)(() =>
        {
            using (var dialog = new SaveFileDialog { Filter = "JSON|*.json", FileName = "LMT_RC6_diagnostica.json" })
                if (dialog.ShowDialog(this) == DialogResult.OK) File.Copy(Path.Combine(root, "diagnostica.json"), dialog.FileName, true);
        }));
    }

    private void Backup()
    {
        if (!Program.OwnedService()) throw new InvalidOperationException("Completa la prima configurazione.");
        using (var controller = new ServiceController(Program.ServiceName))
            if (controller.Status != ServiceControllerStatus.Stopped) throw new InvalidOperationException("Arresta il servizio prima del backup.");
        var output = Program.CallPython(Program.Install, root, "backup"); Program.Require(output); Display(output.Output);
    }

    private void Restore()
    {
        if (!Program.OwnedService()) throw new InvalidOperationException("Completa la prima configurazione.");
        string archive = (string)Invoke((Func<string>)(() =>
        {
            using (var dialog = new OpenFileDialog { Filter = "Backup LMT|*.zip", InitialDirectory = Path.Combine(root, "backups") })
                return dialog.ShowDialog(this) == DialogResult.OK ? dialog.FileName : "";
        }));
        if (archive.Length == 0) return;
        var output = Program.CallPython(Program.Install, root, "restore", "--backup", archive);
        Program.Require(output); Display("Ripristino estratto separatamente.\r\n" + output.Output);
    }
}
