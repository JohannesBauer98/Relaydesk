#if WINDOWS
using System;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;

namespace Relaydesk;

// Keep named kernel objects private to this test process. No real user SID
// or privileged session is involved, even on an elevated CI runner.
internal sealed class WindowsIdentity : IDisposable
{
    internal static bool Elevated;
    internal static readonly string Id = "fixture-" + Guid.NewGuid().ToString("N");
    internal static WindowsIdentity GetCurrent() => new();
    internal WindowsIdentity User => this;
    internal string Value => Id;
    public void Dispose() { }
}

internal sealed class WindowsPrincipal(WindowsIdentity identity)
{
    internal bool IsInRole(System.Security.Principal.WindowsBuiltInRole role) =>
        identity.User != null && role == System.Security.Principal.WindowsBuiltInRole.Administrator
        && WindowsIdentity.Elevated;
}

public partial class MainWindow
{
    // Test assembly only. Run the handlers without showing or focusing a window.
    internal static MainWindow? Shown;
    public new void Show() => Shown = this;
    public new bool Activate() => true;

    internal async Task CheckReveal(EventWaitHandle signal)
    {
        while (worker != null) await Task.Delay(10);
        Require(!running && !revealed, "Manual launch must not resume the worker");
        signal.Set();
        while (!revealed) await Task.Delay(10);
        Require(!running, "A second instance only reveals the window");
        QuitApp();
    }
}

public partial class App
{
    private int? exitCode;
    private bool checking;
    public new void Shutdown() => Shutdown(0);
    public new void Shutdown(int code)
    {
        if (checking) exitCode = code;
        else base.Shutdown(code);
    }

    internal async Task CheckStartup()
    {
        checking = true;
        try
        {
            WindowsIdentity.Elevated = true;
            Start([]);
            if (exitCode != 1 || !MessageBox.LastText.Contains("administrator"))
                throw new Exception("Elevated launch must be refused");
            WindowsIdentity.Elevated = false;
            using (new Mutex(false, @"Global\RelaydeskAgent-" + WindowsIdentity.Id))
            {
                exitCode = null;
                Start([]);
                if (exitCode != 0 || !MessageBox.LastText.Contains("another session"))
                    throw new Exception("Missing cross-session warning");
                instance!.Dispose();
                reveal!.Dispose();
                using var signal = new EventWaitHandle(false, EventResetMode.AutoReset,
                    @"Local\RelaydeskReveal-" + WindowsIdentity.Id);
                foreach (var login in new[] { true, false })
                {
                    exitCode = null;
                    Start(login ? ["--login"] : []);
                    if (exitCode != 0 || signal.WaitOne(0) == login)
                        throw new Exception("Only a manual launch should signal the first instance");
                    instance!.Dispose();
                    reveal!.Dispose();
                }
            }

            exitCode = null;
            Relaydesk.MainWindow.Shown = null;
            Start([]);
            if (exitCode != null || Relaydesk.MainWindow.Shown == null || listener == null)
                throw new Exception("First instance must install the reveal listener");
            await Relaydesk.MainWindow.Shown.CheckReveal(reveal!);
        }
        finally
        {
            checking = false;
        }
    }
}
#endif
