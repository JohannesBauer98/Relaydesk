using System;
using System.Security.Principal;
using System.Threading;
using System.Windows;

namespace Relaydesk;

public partial class App : Application
{
    private Mutex? instance;
    private EventWaitHandle? reveal;
    private RegisteredWaitHandle? listener;

    protected override void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);
        Start(e.Args);
    }

    private void Start(string[] args)
    {
        if (args is ["--screenshot", var path])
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

        // A second launch can only request that the existing window be shown.
        reveal = new EventWaitHandle(false, EventResetMode.AutoReset,
            @"Local\RelaydeskReveal-" + identity.User.Value, out bool newSignal);
        instance = new Mutex(false, @"Global\RelaydeskAgent-" + identity.User.Value, out bool first);
        if (!first)
        {
            if (newSignal)
                MessageBox.Show("Relaydesk is running in another session.", "Relaydesk Agent");
            else if (args is not ["--login"])
                reveal.Set();
            Shutdown();
            return;
        }

        var window = new MainWindow();
        listener = ThreadPool.RegisterWaitForSingleObject(reveal,
            (_, _) => Dispatcher.InvokeAsync(window.Reveal), null, Timeout.Infinite, false);
        window.Show();
        window.Initialize(args is ["--login"]);
    }

    protected override void OnExit(ExitEventArgs e)
    {
        listener?.Unregister(null);
        reveal?.Dispose();
        instance?.Dispose();
        base.OnExit(e);
    }
}
