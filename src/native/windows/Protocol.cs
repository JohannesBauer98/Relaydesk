using System.Collections.Generic;
using System.IO;
using System.Text.Json;

namespace Relaydesk;

internal sealed record Settings(string url, string mode = "managed")
{
    internal string Verification(string token) =>
        JsonSerializer.Serialize(new { url, mode, token = token.Trim() });
}

internal sealed record Reply(string status, Settings? profile, Dictionary<string, bool>? checks, string? revision = null)
{
    internal static Reply Parse(string line)
    {
        var reply = JsonSerializer.Deserialize<Reply>(line);
        if (reply == null || string.IsNullOrWhiteSpace(reply.status)
            || reply.profile is { mode: not ("managed" or "desktop") })
            throw new InvalidDataException();
        return reply;
    }
}
