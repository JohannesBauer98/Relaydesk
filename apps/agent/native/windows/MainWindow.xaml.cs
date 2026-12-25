using Microsoft.Win32;
using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.Json;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using Forms = System.Windows.Forms;

namespace Relaydesk;

public partial class MainWindow : Window
{
    private const string RunKey = @"Software\Microsoft\Windows\CurrentVersion\Run";
    private const string RunName = "Relaydesk Agent";
    private static readonly string Command = $"\"{Environment.ProcessPath}\" --login";
    private const string Preferences = @"Software\Relaydesk\Agent";
    private IconSettings icons = new(true, true);
    private bool revealed;
    private Forms.NotifyIcon? tray;
    private Process? worker;
    private Settings? saved;
    private string revision = "";
    private bool running, quitting, stopping;
    private Settings Current => new(Url.Text.Trim(), Mode.SelectedIndex == 1 ? "desktop" : "managed");

    public MainWindow()
    {
        InitializeComponent();
        Mode.SelectionChanged += (_, _) => Refresh();
        Url.TextChanged += (_, _) => Refresh();
        Token.PasswordChanged += (_, _) => Refresh();
        Closing += (_, e) =>
        {
            if (!quitting) { Hide(); e.Cancel = true; }
            else if (worker != null) { Stop(); e.Cancel = true; }
        };
        Closed += (_, _) => tray?.Dispose();
    }

    public async void Initialize(bool login)
    {
        var menu = new Forms.ContextMenuStrip();
        menu.Items.Add("Show Relaydesk", null, (_, _) => Reveal());
        menu.Items.Add("Stop agent", null, (_, _) => Stop());
        menu.Items.Add("Quit", null, (_, _) => QuitApp());
        tray = new Forms.NotifyIcon {
            Text = Title, Icon = System.Drawing.Icon.ExtractAssociatedIcon(Environment.ProcessPath!),
            ContextMenuStrip = menu
        };
        try
        {
            using var key = Registry.CurrentUser.OpenSubKey(Preferences);
            icons = IconSettings.Read(key?.GetValue("Icons"));
        }
        catch (Exception) { TaskbarIcon.IsEnabled = TrayIcon.IsEnabled = false; }
        ApplyIcons();
        tray.DoubleClick += (_, _) => Reveal();
        try
        {
            using var key = Registry.CurrentUser.OpenSubKey(RunKey);
            Login.IsChecked = Equals(key?.GetValue(RunName), Command);
        }
        catch (Exception) { Login.IsEnabled = false; }
        if (!await Execute("load") || quitting) return;
        await Execute("checks");
        if (!quitting && saved != null && login && Login.IsChecked == true)
        {
            if (!revealed) Hide();
            await Execute("start");
        }
    }

    private void ApplyIcons()
    {
        TaskbarIcon.IsChecked = ShowInTaskbar = icons.Taskbar;
        TrayIcon.IsChecked = icons.Tray;
        if (tray != null) tray.Visible = icons.Tray;
    }

    private void ChangeIcons(object sender, RoutedEventArgs e)
    {
        var next = new IconSettings(TaskbarIcon.IsChecked == true, TrayIcon.IsChecked == true);
        try
        {
            using var key = Registry.CurrentUser.CreateSubKey(Preferences);
            key.SetValue("Icons", next.Value);
            icons = next;
        }
        catch (Exception) { Status.Text = "Cannot save icon settings."; }
        ApplyIcons();
    }

    private void Quit(object sender, RoutedEventArgs e) => QuitApp();

    private void QuitApp()
    {
        quitting = true;
        Close();
    }

    internal void Reveal()
    {
        if (quitting) return;
        revealed = true;
        Show();
        WindowState = WindowState.Normal;
        Activate();
    }

    private void ChangeLogin(object sender, RoutedEventArgs e)
    {
        try
        {
            using var key = Registry.CurrentUser.CreateSubKey(RunKey);
            if (Login.IsChecked == true)
            {
                if (Command.Length > 260) throw new IOException();
                key.SetValue(RunName, Command, RegistryValueKind.String);
            }
            else if (Equals(key.GetValue(RunName), Command))
                key.DeleteValue(RunName, false);
        }
        catch (Exception)
        {
            Login.IsChecked = Login.IsChecked != true;
            Status.Text = "Cannot update sign-in settings. Check the install path and registry access.";
        }
    }

    private void Apply(Settings? profile, string? version = null)
    {
        entries = [];
        AppList.Children.Clear();
        revision = version ?? "";
        saved = profile;
        Mode.SelectedIndex = saved?.mode == "desktop" ? 1 : 0;
        Url.Text = saved?.url ?? "";
        Token.Clear();
        Token.ToolTip = saved == null ? "Paste the token from Computers." : "Leave blank to reuse the saved token for this console.";
    }

    private void Refresh()
    {
        bool idle = worker == null;
        Fields.IsEnabled = Recheck.IsEnabled = Mode.IsEnabled = idle;
        ManagedPanel.Visibility = Current.mode == "managed" ? Visibility.Visible : Visibility.Collapsed;
        Reload.IsEnabled = AppList.IsEnabled = CanEditApps && !loadingApps;
        if (Current.mode == "desktop") AccessStatus.Text = "";
        else if (!CanEditApps) AccessStatus.Text = "Verify and save to choose apps.";
        ModeNote.Text = Current.mode == "managed"
            ? "Selected apps · Choose apps in App access."
            : "Full desktop access · The server and OpenAI receive full-screen screenshots.";
        AccessNote.Text = (running ? "Stop the agent to change desktop mode. " : "") +
            (Current.mode == "managed" ? "The server and OpenAI receive the selected window and launcher."
            : "The agent can control the full desktop. Saving clears the app list. The server and OpenAI receive full-screen screenshots.");
        Save.IsEnabled = idle && Current.url.Length > 0 && (Token.Password.Length > 0 || Current.url == saved?.url);
        Forget.IsEnabled = idle && saved != null;
        Go.IsEnabled = running ? !stopping : idle && saved == Current && Token.Password.Length == 0;
        Go.Content = running ? "Stop agent" : "Start agent";
    }

    private static ProcessStartInfo Helper(string action)
    {
        var path = Path.Combine(AppContext.BaseDirectory, "worker", "relaydesk-worker.exe");
        var info = new ProcessStartInfo(path) {
            UseShellExecute = false, CreateNoWindow = true,
            WorkingDirectory = AppContext.BaseDirectory,
            RedirectStandardInput = true, StandardInputEncoding = new UTF8Encoding(false),
            RedirectStandardOutput = true, StandardOutputEncoding = Encoding.UTF8,
            RedirectStandardError = true
        };
        info.ArgumentList.Add(action);
        return info;
    }

    private LocalApp[] entries = [];
    private bool loadingApps;
    private bool CanEditApps => saved == Current && Current.mode == "managed"
        && Token.Password.Length == 0 && (worker == null || running);

    private async void OpenAccess(object sender, RoutedEventArgs e)
    {
        if (IsLoaded && AppTab.IsSelected && e.OriginalSource == sender) await Access();
    }

    private async void ReloadAccess(object sender, RoutedEventArgs e) => await Access();

    private void FilterApps(object sender, RoutedEventArgs e) => RenderApps();

    private void RenderApps()
    {
        AppList.Children.Clear();
        foreach (var group in LocalApp.Groups(entries, Search.Text))
        {
            AppList.Children.Add(new System.Windows.Controls.TextBlock {
                Text = group.Key ? "Allowed apps" : "Other apps",
                FontWeight = FontWeights.SemiBold, Margin = new Thickness(0, 12, 0, 3)
            });
            foreach (var app in group)
            {
                var box = new System.Windows.Controls.CheckBox {
                    Content = new System.Windows.Controls.TextBlock { Text = app.name },
                    IsChecked = app.allowed, ToolTip = app.path, Margin = new Thickness(0, 9, 0, 9)
                };
                box.Click += async (_, _) => await Access(app);
                AppList.Children.Add(box);
            }
        }
        if (AppList.Children.Count == 0 && Search.Text.Length > 0)
            AppList.Children.Add(new System.Windows.Controls.TextBlock { Text = "No matching apps" });
    }

    private async Task Access(LocalApp? app = null)
    {
        if (!CanEditApps || loadingApps) return;
        loadingApps = true;
        Refresh();
        AccessStatus.Text = "Checking local app access…";
        var request = new AccessRequest(revision, app?.path, !app?.allowed);
        using var child = new Process { StartInfo = Helper("apps") };
        try
        {
            child.Start();
            var drain = child.StandardError.BaseStream.CopyToAsync(Stream.Null);
            await child.StandardInput.WriteLineAsync(JsonSerializer.Serialize(request));
            child.StandardInput.Close();
            var output = await child.StandardOutput.ReadToEndAsync();
            await child.WaitForExitAsync();
            await drain;
            if (revision != request.revision) return;
            var reply = Reply.Parse(output);
            if (child.ExitCode == 0 && reply.allowed is { } allowed)
                entries = entries.Select(item => item with { allowed = allowed.Contains(item.path) }).ToArray();
            else
                entries = child.ExitCode == 0 && reply.apps != null ? reply.apps : [];
            AccessStatus.Text = child.ExitCode != 0 ? reply.status : entries.Length == 0
                ? "No supported apps found." : $"{entries.Count(a => a.allowed)} allowed · Saved locally";
        }
        catch (Exception)
        {
            entries = [];
            AccessStatus.Text = "Cannot update local app access. Refresh and try again.";
        }
        finally
        {
            loadingApps = false;
            RenderApps();
            Refresh();
        }
    }

    private async Task<bool> Execute(string action)
    {
        if (worker != null) return false;
        var info = Helper(action);
        if (action == "start")
        {
            info.ArgumentList.Add(Current.mode);
            info.ArgumentList.Add(revision);
        }
        using var child = new Process { StartInfo = info };
        worker = child;
        if (action == "checks") Checks.ItemsSource = null;
        running = action == "start";
        Status.Text = running ? "Starting agent…" : "Checking settings…";
        Refresh();
        try
        {
            child.Start();
            var drain = child.StandardError.BaseStream.CopyToAsync(Stream.Null);
            if (action == "verify")
            {
                var args = Current.Verification(Token.Password);
                Token.Clear();
                await child.StandardInput.WriteLineAsync(args);
            }
            if (!running) child.StandardInput.Close();
            Reply? reply = null;
            while (await child.StandardOutput.ReadLineAsync() is string line)
            {
                reply = Reply.Parse(line);
                Status.Text = reply.status;
                if (tray != null && running)
                {
                    var text = Title + " · " + reply.status;
                    tray.Text = text.Length > 63 ? text[..63] : text;
                }
                if (reply.checks != null)
                    Checks.ItemsSource = reply.Rows;
            }
            await child.WaitForExitAsync();
            await drain;
            if (reply == null) throw new InvalidDataException();
            if (child.ExitCode != 0)
            {
                if (child.ExitCode != 1) RecordFailure(child.ExitCode);
                return false;
            }
            if (action is "load" or "verify" or "forget") Apply(reply.profile, reply.revision);
            return true;
        }
        catch (Exception)
        {
            RecordFailure(255);
            Status.Text = "Agent unavailable. Check the installation and restart Relaydesk.";
            try { child.StandardInput.Close(); } catch (Exception) { }
            return false;
        }
        finally
        {
            if (tray != null) tray.Text = Title;
            worker = null;
            stopping = running = false;
            Refresh();
            if (quitting) Close();
        }
    }

    private static void RecordFailure(int code)
    {
        try
        {
            var home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
            var path = Path.Combine(home, ".relaydesk-helper-failure");
            var temp = path + Guid.NewGuid().ToString("N");
            File.WriteAllText(temp, ((uint)code).ToString(System.Globalization.CultureInfo.InvariantCulture));
            File.Move(temp, path, true);
        }
        catch (Exception) { /* Diagnostics cannot block shutdown. */ }
    }

    private void Stop()
    {
        if (!running || worker == null || stopping) return;
        stopping = true;
        Status.Text = "Stopping agent…";
        Refresh();
        try { worker.StandardInput.Close(); } catch (IOException) { }
    }

    private async void Toggle(object sender, RoutedEventArgs e)
    {
        if (running) Stop();
        else await Execute("start");
    }

    private async void Verify(object sender, RoutedEventArgs e)
    {
        if (await Execute("verify") && AppTab.IsSelected) await Access();
    }
    private void Explain(object sender, RoutedEventArgs e)
    {
        if (sender is FrameworkElement { DataContext: DesktopCheck { Hint: string hint } check })
            MessageBox.Show(this, hint, check.Name, MessageBoxButton.OK, MessageBoxImage.Information);
    }

    private async void ExportDiagnostics(object sender, RoutedEventArgs e)
    {
        Support.IsEnabled = false;
        try
        {
            using var child = Process.Start(Helper("diagnostics")) ?? throw new IOException();
            child.StandardInput.Close();
            var drain = child.StandardError.BaseStream.CopyToAsync(Stream.Null);
            var line = await child.StandardOutput.ReadLineAsync();
            await child.WaitForExitAsync();
            await drain;
            if (child.ExitCode != 0 || line == null || line.Length > 8000000) throw new InvalidDataException();
            var reply = Reply.Parse(line);
            var bytes = Convert.FromBase64String(reply.archive ?? throw new InvalidDataException());
            if (MessageBox.Show(this, reply.status + "\nSave this private ZIP locally?", "Diagnostics",
                MessageBoxButton.OKCancel) != MessageBoxResult.OK) return;
            var picker = new SaveFileDialog { FileName = Path.GetFileName(reply.filename ?? "Relaydesk.zip"),
                DefaultExt = ".zip", Filter = "Support archive|*.zip" };
            if (picker.ShowDialog(this) == true)
                await File.WriteAllBytesAsync(picker.FileName, bytes);
        }
        catch (Exception)
        {
            MessageBox.Show(this, "Cannot export diagnostics. Check the helper and destination.");
        }
        finally { Support.IsEnabled = true; }
    }

    private async void Check(object sender, RoutedEventArgs e) => await Execute("checks");

    private async void Remove(object sender, RoutedEventArgs e)
    {
        if (MessageBox.Show(this, "Delete saved settings from Windows Credential Manager?",
                            Title, MessageBoxButton.YesNo) == MessageBoxResult.Yes)
            await Execute("forget");
    }

    public void Screenshot(string path)
    {
        Apply(new Settings("https://relaydesk.example.com"));
        Login.IsChecked = true;
        Status.Text = "Verified and saved · Ready to start";
        Checks.ItemsSource = new[] {
            new DesktopCheck("Running without elevation", true, "Sample instructions"),
            new DesktopCheck("Active, unlocked Windows desktop", true, "Sample instructions")
        };
        Refresh();
        var root = (System.Windows.Controls.ScrollViewer)Content;
        root.Background = Background;
        root.Measure(new Size(500, double.PositiveInfinity));
        root.Arrange(new Rect(0, 0, 500, root.DesiredSize.Height));
        root.UpdateLayout();
        var image = new RenderTargetBitmap(500, (int)Math.Ceiling(root.ActualHeight), 96, 96, PixelFormats.Pbgra32);
        image.Render(root);
        var png = new PngBitmapEncoder();
        png.Frames.Add(BitmapFrame.Create(image));
        using var file = File.Create(path);
        png.Save(file);
    }
}
