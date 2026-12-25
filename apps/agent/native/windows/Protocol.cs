using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;

namespace Relaydesk;

internal sealed record Settings(string url, string mode = "managed")
{
    internal string Verification(string token) =>
        JsonSerializer.Serialize(new { url, mode, token = token.Trim() });
}

internal sealed record LocalApp(string name, string path, bool allowed)
{
    internal static IEnumerable<IGrouping<bool, LocalApp>> Groups(IEnumerable<LocalApp> apps, string search) =>
        apps.Where(a => a.name.Contains(search, System.StringComparison.OrdinalIgnoreCase))
            .OrderBy(a => a.name, System.StringComparer.CurrentCultureIgnoreCase)
            .GroupBy(a => a.allowed).OrderByDescending(group => group.Key);
}
internal sealed record AccessRequest(string revision, string? path = null, bool? allow = null);

internal sealed record DesktopCheck(string Name, bool Ready, string? Hint)
{
    public string Status => Ready ? "✓ Ready" : "⚠ Check";
}

internal sealed record Reply(string status, Settings? profile, Dictionary<string, bool>? checks, string? revision = null,
    Dictionary<string, string>? guidance = null, LocalApp[]? apps = null, string[]? allowed = null,
    string? archive = null, string? filename = null)
{
    internal IEnumerable<DesktopCheck> Rows =>
        checks?.Select(pair => new DesktopCheck(pair.Key, pair.Value, guidance?.GetValueOrDefault(pair.Key)))
        ?? Enumerable.Empty<DesktopCheck>();

    internal static Reply Parse(string line)
    {
        var reply = JsonSerializer.Deserialize<Reply>(line);
        if (reply == null || string.IsNullOrWhiteSpace(reply.status)
            || reply.profile is { mode: not ("managed" or "desktop") })
            throw new InvalidDataException();
        return reply;
    }
}
