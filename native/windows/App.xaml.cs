using System;
using System.Security.Principal;
using System.Threading;
using System.Windows;

namespace Relaydesk;

public partial class App : Application
{
    private Mutex? instance;

    protected override void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);
        if (e.Args is ["--screenshot", var path])
        {
            new MainWindow().Screenshot(path);
            Shutdown();
            return;
        }

        using var identity = WindowsIdentity.GetCurrent();
        if (identity.User == null || new WindowsPrincipal(identity).IsInRole(WindowsBuiltInRole.Administrator))
        {
            MessageBox.Show("Run Relaydesk without administrator rights.", "Relaydesk Agent");
            Shutdown(1);
            return;
        }

        instance = new Mutex(false, @"Global\RelaydeskAgent-" + identity.User.Value, out bool first);
        if (!first)
        {
            MessageBox.Show("Relaydesk is already running. Check the notification area.", "Relaydesk Agent");
            Shutdown();
            return;
        }

        var window = new MainWindow();
        window.Show();
        window.Initialize(e.Args is ["--login"]);
    }

    protected override void OnExit(ExitEventArgs e)
    {
        instance?.Dispose();
        base.OnExit(e);
    }
}
