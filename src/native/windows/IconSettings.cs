namespace Relaydesk;

// One per-user DWORD so the two choices are saved together.
internal readonly record struct IconSettings(bool Taskbar, bool Tray)
{
    public int Value => (Taskbar ? 1 : 0) | (Tray ? 2 : 0);

    public static IconSettings Read(object? value) =>
        value is int flags and >= 0 and <= 3
            ? new((flags & 1) != 0, (flags & 2) != 0)
            : new(true, true);
}
