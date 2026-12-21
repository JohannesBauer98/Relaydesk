using System.Collections.Generic;
using System.IO;
using System.Text.Json;

namespace Relaydesk;

internal sealed record Settings(string url)
{
    internal string Verification(string token) =>
        JsonSerializer.Serialize(new { url, token = token.Trim() });
}

internal sealed record Reply(string status, Settings? profile, Dictionary<string, bool>? checks)
{
    internal static Reply Parse(string line)
    {
        var reply = JsonSerializer.Deserialize<Reply>(line);
        if (reply == null || string.IsNullOrWhiteSpace(reply.status))
            throw new InvalidDataException();
        return reply;
    }
}
