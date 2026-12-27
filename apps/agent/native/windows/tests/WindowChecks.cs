#if WINDOWS
using System;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;

namespace Relaydesk;

// Test assembly only. Keep the fixture out of the sign-in registry and
// redirect helper failure markers into this run's private directory.
internal static class Environment
{
    internal static readonly string Home = Directory.CreateTempSubdirectory().FullName;
    public static string? ProcessPath => System.Environment.ProcessPath;
    public enum SpecialFolder { UserProfile }
    public static string GetFolderPath(SpecialFolder _) => Home;
}

// Intercept modal prompts so the offscreen fixture never opens a system dialog.
internal static class MessageBox
{
    internal static MessageBoxResult Decision = MessageBoxResult.No;
    internal static string LastText = "";
    internal static MessageBoxResult Show(Window owner, string text, string title,
        MessageBoxButton buttons) => Show(owner, text, title, buttons, MessageBoxImage.None);
    internal static MessageBoxResult Show(Window owner, string text, string title,
        MessageBoxButton buttons, MessageBoxImage image)
    {
        LastText = text;
        return Decision;
    }

    internal static void Show(string text, string title) => LastText = text;
}

internal sealed class Registry : IDisposable
{
    public static readonly Registry CurrentUser = new();
    public bool Denied;
    public object? Icons, Login;
    public Registry CreateSubKey(string _) => Denied ? throw new UnauthorizedAccessException() : this;
    public Registry OpenSubKey(string name) => CreateSubKey(name);
    public object? GetValue(string name) => name == "Icons" ? Icons : Login;
    public void SetValue(string name, object value, Microsoft.Win32.RegistryValueKind kind = default)
    {
        if (name == "Icons") Icons = value;
        else Login = value;
    }
    public void DeleteValue(string name, bool _) => Login = null;
    public void Dispose() { }
}

// Save the real startup event while offscreen checks run. Only the screenshot
// path can enter App.OnStartup. Normal startup would touch the desktop.
internal sealed class PreviewApp : App
{
    private StartupEventArgs? launch;
    protected override void OnStartup(StartupEventArgs e) => launch = e;

    internal void Finish()
    {
        if (launch?.Args is not ["--screenshot", var path]) throw new InvalidOperationException();
        base.OnStartup(launch);
        if (!File.Exists(path)) throw new IOException("Missing preview");
    }
}

internal static class WindowChecks
{
    public static void Run(bool preview)
    {
        var thread = new Thread(() => {
            Application app = preview ? new PreviewApp() : new Application();
            app.ShutdownMode = ShutdownMode.OnExplicitShutdown;
            var dispatcher = Dispatcher.CurrentDispatcher;
            SynchronizationContext.SetSynchronizationContext(new DispatcherSynchronizationContext(dispatcher));
            var folder = Path.Combine(AppContext.BaseDirectory, "worker");
            if (Directory.Exists(folder)) throw new IOException("Build tests in a clean output folder.");
            Directory.CreateDirectory(folder);
            try
            {
                foreach (var suffix in new[] { ".dll", ".runtimeconfig.json", ".deps.json", ".exe" })
                {
                    var name = "ProtocolTests" + suffix;
                    File.Copy(Path.Combine(AppContext.BaseDirectory, name),
                        Path.Combine(folder, suffix == ".exe" ? "relaydesk-worker.exe" : name));
                }
                var work = CheckAll(app);
                var frame = new DispatcherFrame();
                work.GetAwaiter().OnCompleted(() => frame.Continue = false);
                Dispatcher.PushFrame(frame);
                work.GetAwaiter().GetResult();
            }
            finally
            {
                if (app is PreviewApp check) check.Finish();
                else app.Shutdown();
                Dispatcher.CurrentDispatcher.Invoke(() => { }, DispatcherPriority.ApplicationIdle);
                // Windows may briefly keep a mapped helper DLL locked after exit.
                for (int attempt = 0; ; attempt++)
                {
                    try
                    {
                        Directory.Delete(folder, true);
                        break;
                    }
                    catch (Exception ex) when (attempt < 50 && ex is IOException or UnauthorizedAccessException)
                    {
                        Thread.Sleep(100);
                    }
                }
                Directory.Delete(Environment.Home, true);
            }
        });
        thread.SetApartmentState(ApartmentState.STA);
        thread.Start();
        if (!thread.Join(TimeSpan.FromSeconds(60))) throw new TimeoutException("WPF checks stalled.");
    }

    private static async Task CheckAll(Application app)
    {
        await MainWindow.CheckFixture();
        if (app is PreviewApp preview) await preview.CheckStartup();
    }

    public static int Worker(string[] args)
    {
        switch (args[0])
        {
            case "load":
                Console.WriteLine("""{"status":"Loaded","revision":"rev","profile":{"url":"https://example.test","mode":"managed"}}""");
                break;
            case "verify":
                using (var request = JsonDocument.Parse(Console.ReadLine()!))
                    if (request.RootElement.GetProperty("token").GetString() != "fixture")
                    {
                        Console.WriteLine("""{"status":"Denied"}""");
                        return 1;
                    }
                Console.WriteLine("""{"status":"Saved","revision":"rev","profile":{"url":"https://example.test","mode":"managed"}}""");
                break;
            case "apps":
                using (var request = JsonDocument.Parse(Console.ReadLine()!))
                {
                    var root = request.RootElement;
                    if (root.GetProperty("revision").GetString() != "rev") return 2;
                    Console.WriteLine(root.GetProperty("allow").ValueKind == JsonValueKind.False
                        ? """{"status":"Saved","allowed":[]}"""
                        : """{"status":"Apps","apps":[{"name":"Viewer","path":"V","allowed":true}]}""");
                }
                break;
            case "start":
                if (!args.SequenceEqual(new[] { "start", "managed", "rev" })) return 2;
                Console.WriteLine("""{"status":"Online"}""");
                Console.WriteLine("""{"status":"Paused \u00b7 Waiting for approval"}""");
                if (System.Environment.GetEnvironmentVariable("RELAYDESK_FIXTURE_CLEANUP") == "1")
                    Console.WriteLine("""{"status":"Checking window for cleanup"}""");
                Console.ReadLine();
                Console.WriteLine("""{"status":"Stopped"}""");
                break;
            case "checks": Console.WriteLine("""{"status":"Ready","checks":{"Display":true}}"""); break;
            case "forget": Console.WriteLine("""{"status":"Removed"}"""); break;
            case "invalid": Console.WriteLine("invalid"); break;
            case "error": Console.WriteLine("""{"status":"Failed"}"""); return 3;
            default: return 2;
        }
        return 0;
    }
}

public partial class MainWindow
{
    private static void Require(bool ok, string description)
    {
        if (!ok) throw new Exception(description);
    }

    private async Task WaitForStartup(bool resume)
    {
        // Initialize runs load, checks and optionally start in separate processes.
        // The worker can be null between them while the dispatcher resumes Initialize.
        var expected = resume ? "Paused · Waiting for approval" : "Ready";
        var timeout = Task.Delay(TimeSpan.FromSeconds(10));
        while (Status.Text != expected || (!resume && worker != null))
        {
            if (timeout.IsCompleted) throw new TimeoutException($"Startup did not reach {expected}.");
            await Task.Delay(10);
        }
    }

    internal static async Task CheckFixture()
    {
        var window = new MainWindow();
        var e = new RoutedEventArgs();
        var png = Path.Combine(Environment.Home, "sample.png");
        window.Screenshot(png);
        Require(File.ReadAllBytes(png).Take(4).SequenceEqual(new byte[] { 137, 80, 78, 71 }), "Preview image");
        window.Apply(null);
        window.Refresh();
        Require(!window.Go.IsEnabled && !window.Save.IsEnabled, "Initial controls");
        window.Mode.SelectedIndex = 1;
        Require(window.ManagedPanel.Visibility == Visibility.Collapsed, "Full desktop mode");
        window.Mode.SelectedIndex = 0;
        window.Login.IsChecked = true;
        window.ChangeLogin(window, e);
        Require(Registry.CurrentUser.Login != null, "Login registration");
        window.Login.IsChecked = false;
        window.ChangeLogin(window, e);
        Require(Registry.CurrentUser.Login == null, "Login removal");
        window.TrayIcon.IsChecked = false;
        window.ChangeIcons(window, e);
        Registry.CurrentUser.Denied = true;
        window.TrayIcon.IsChecked = true;
        window.ChangeIcons(window, e);
        Require(window.TrayIcon.IsChecked == false, "Restore saved icons on failure");
        window.Login.IsChecked = true;
        window.ChangeLogin(window, e);
        Require(window.Login.IsChecked == false, "Restore login on failure");
        window.Url.Text = "https://example.test";
        window.Token.Password = "wrong";
        Require(!await window.Execute("verify") && window.Token.Password == "", "Clear refused credentials");
        window.Token.Password = "fixture";
        Require(await window.Execute("verify") && window.Go.IsEnabled, "Enable start after verification");
        await window.Access();
        Require(window.entries.Single().allowed, "List apps");
        window.Search.Text = "missing";
        Require(((TextBlock)window.AppList.Children[0]).Text == "No matching apps", "Empty search");
        window.Search.Clear();
        var box = window.AppList.Children.OfType<CheckBox>().Single();
        box.RaiseEvent(new RoutedEventArgs(CheckBox.ClickEvent));
        while (window.loadingApps) await Task.Delay(10);
        Require(!window.entries.Single().allowed, "Revoke local access");
        window.entries = Enumerable.Range(1, 65)
            .Select(i => new LocalApp($"Reader {i}", $"R{i}", i <= 64)).ToArray();
        window.Search.Text = "Reader 65";
        Require(!window.AppList.Children.OfType<CheckBox>().Single().IsEnabled,
            "Keep unapproved apps visible but disabled at the grant limit");
        window.Search.Text = "";
        Require(window.AppList.Children.OfType<CheckBox>().Count(item => item.IsEnabled) == 64,
            "Always allow revocation");
        await window.Access();
        Require(await window.Execute("checks") && window.Checks.Items.Count == 1, "Diagnostic rows");
        var running = window.Execute("start");
        Require(!await window.Execute("verify"), "Reject overlapping verification");
        while (!running.IsCompleted && window.Status.Text != "Paused · Waiting for approval") await Task.Delay(10);
        window.Stop();
        window.Stop();
        Require(await running && window.Status.Text == "Stopped", "Stop by closing input");
        System.Environment.SetEnvironmentVariable("RELAYDESK_FIXTURE_CLEANUP", "1");
        var cleanup = window.Execute("start");
        while (!cleanup.IsCompleted && window.Status.Text != "Checking window for cleanup") await Task.Delay(10);
        Require(window.running, "Cleanup keeps the worker active");
        window.Stop();
        Require(await cleanup && window.Status.Text == "Stopped", "Stop during cleanup");
        System.Environment.SetEnvironmentVariable("RELAYDESK_FIXTURE_CLEANUP", null);
        var marker = Path.Combine(Environment.Home, ".relaydesk-helper-failure");
        Require(!await window.Execute("invalid") && File.ReadAllText(marker) == "255", "Malformed output");
        Require(!await window.Execute("error") && File.ReadAllText(marker) == "3", "Helper exit status");
        using (File.OpenRead(marker))
        {
            RecordFailure(99);
            Require(File.ReadAllText(marker) == "3", "Locked diagnostics must not block shutdown");
        }
        var guidance = (DockPanel)window.Checks.ItemTemplate.LoadContent();
        var howTo = guidance.Children.OfType<Button>().Single();
        howTo.DataContext = new DesktopCheck("Screen", false, "Use a test session");
        howTo.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        Require(MessageBox.LastText == "Use a test session", "Explain permission guidance");
        window.revision = "invalid";
        await window.Access();
        Require(window.entries.Length == 0 && window.AccessStatus.Text.StartsWith("Cannot update"),
            "Discard access list after missing helper reply");
        window.revision = "rev";
        var stale = window.Access();
        window.revision = "changed";
        await stale;
        Require(window.entries.Length == 0 && !window.loadingApps, "Ignore stale helper response");
        window.Remove(window, e);
        Require(window.saved != null && window.worker == null, "Cancel forget keeps settings");
        MessageBox.Decision = MessageBoxResult.Yes;
        window.Remove(window, e);
        while (window.worker != null) await Task.Delay(10);
        Require(window.saved == null && !window.Go.IsEnabled && window.entries.Length == 0, "Confirmed forget");
        window.Quit(window, e);

        var denied = new MainWindow { icons = new IconSettings(false, false) };
        denied.Initialize(false);
        await denied.WaitForStartup(resume: false);
        Require(!denied.Login.IsEnabled && !denied.TaskbarIcon.IsEnabled && !denied.TrayIcon.IsEnabled,
            "Unreadable settings must disable related controls");
        denied.QuitApp();

        Registry.CurrentUser.Denied = false;
        Registry.CurrentUser.Icons = 0;
        Registry.CurrentUser.Login = Command;
        var login = new MainWindow();
        login.Initialize(true);
        await login.WaitForStartup(resume: true);
        Require(login.running && login.Login.IsChecked == true, "Resume the saved profile on login");
        login.tray!.ContextMenuStrip!.Items[0].PerformClick();
        Require(login.revealed && login.WindowState == WindowState.Normal, "Show from tray");
        login.tray.ContextMenuStrip.Items[1].PerformClick();
        while (login.worker != null) await Task.Delay(10);
        Require(login.Status.Text == "Stopped", "Stop from toggle");
        login.Token.Password = "fixture";
        login.Verify(login, e);
        while (login.worker != null) await Task.Delay(10);
        Require(login.Status.Text == "Saved", "Verify via form");
        login.ReloadAccess(login, e);
        while (login.loadingApps) await Task.Delay(10);
        Require(login.entries.Single().allowed, "Refresh access via form");
        login.Check(login, e);
        while (login.worker != null) await Task.Delay(10);
        Require(login.Status.Text == "Ready", "Check via form");
        login.Toggle(login, e);
        Require(login.running, "Start via form");
        login.Close();
        Require(!login.quitting && login.running, "Closing during a run keeps the worker active");
        login.tray.ContextMenuStrip.Items[2].PerformClick();
        while (login.worker != null) await Task.Delay(10);
        Require(login.quitting && !login.running, "Wait for worker before closing");
    }
}
#endif
