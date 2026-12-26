using System;
using System.IO;
using System.Linq;
using System.Text.Json;
using Relaydesk;

#if WINDOWS
if (args.Length != 0 && args is not ["--screenshot", _])
{
    System.Environment.ExitCode = WindowChecks.Worker(args);
    return;
}
WindowChecks.Run(args.Length != 0);
#endif

var mismatch = Reply.Parse("""{"status":"Incompatible agent version. Install the agent from this console."}""");
if (!mismatch.status.StartsWith("Incompatible agent version") || mismatch.profile != null || mismatch.revision != null)
    throw new Exception("A version mismatch must retain the helper message.");

var report = Reply.Parse("""{"status":"Local app access","apps":[{"name":"Reader","path":"Reader.exe","allowed":true}]}""");
if (report.apps?.Single().allowed != true ||
    JsonSerializer.Serialize(new AccessRequest("fixture", "Reader.exe", false)).Contains("token"))
    throw new Exception("App access must use the local revision without credentials.");

var profile = new Settings("https://relaydesk.example.com");
var request = profile.Verification(" test-token ");
using var data = JsonDocument.Parse(request);
if (data.RootElement.GetProperty("token").GetString() != "test-token"
    || data.RootElement.EnumerateObject().Count() != 3
    || request.Contains('\n') || JsonSerializer.Deserialize<Settings>(request) != profile)
    throw new Exception("Verification must preserve public fields and send one trimmed token.");

var loaded = Reply.Parse("""
    {"status":"Profile loaded","profile":{"url":"https://relaydesk.example.com"}}
    """);
if (Reply.Parse("""{"status":"Verified","revision":"fixture"}""").revision != "fixture")
    throw new Exception("Start requires the revision of the displayed registration.");
var desktop = profile with { mode = "desktop" };
if (Reply.Parse("""{"status":"Profile loaded","profile":{"url":"https://relaydesk.example.com","mode":"desktop"}}""").profile != desktop)
    throw new Exception("Direct desktop must survive profile reload.");
if (loaded.profile == desktop || JsonSerializer.Deserialize<Settings>(desktop.Verification("")) != desktop)
    throw new Exception("Mode changes require verification and must round-trip.");
if (loaded.profile != profile || loaded.profile == (profile with { url = "https://other.example.com" }))
    throw new Exception("A changed profile must require verification.");
if (Reply.Parse("""{"status":"Connect this computer","profile":null}""").profile != null)
    throw new Exception("Unexpected saved profile.");
if (Reply.Parse("""{"status":"Check desktop permissions","checks":{"Unlocked":false}}""").checks?["Unlocked"] != false)
    throw new Exception("Missing diagnostic.");
try
{
    Reply.Parse("{}");
    throw new Exception("Missing status accepted.");
}
catch (InvalidDataException) { }
Console.WriteLine("Windows bridge protocol checks passed.");

if (IconSettings.Read(null) != new IconSettings(true, true) ||
    IconSettings.Read(-1) != new IconSettings(true, true))
    throw new Exception("Missing or invalid preferences must keep both icons visible.");
foreach (bool taskbar in new[] { false, true })
foreach (bool tray in new[] { false, true })
{
    var icons = new IconSettings(taskbar, tray);
    if (IconSettings.Read(icons.Value) != icons) throw new Exception("Icon settings lost.");
}

var diagnostics = Reply.Parse("""
    {"status":"Check desktop permissions","checks":{"Elevation":false,"Session":true},
     "guidance":{"Session":"Unlock","Elevation":"Restart"}}
    """).Rows.ToArray();
if (diagnostics[0] != new DesktopCheck("Elevation", false, "Restart") ||
    diagnostics[1] != new DesktopCheck("Session", true, "Unlock") ||
    Reply.Parse("""{"status":"Ready","checks":{"Session":true}}""").Rows.Single().Hint != null)
    throw new Exception("Check guidance must match by name and remain optional.");

LocalApp[] sample = [new("Writer", "W", false), new("Editor", "E", false), new("Viewer", "V", true)];
var groups = LocalApp.Groups(sample, "").ToArray();
if (!groups.Select(g => g.Key).SequenceEqual(new[] { true, false }) ||
    !groups[1].Select(a => a.name).SequenceEqual(new[] { "Editor", "Writer" }) ||
    LocalApp.Groups(sample, "EDIT").Single().Key || LocalApp.Groups(sample, "missing").Any())
    throw new Exception("Show allowed apps first and hide empty groups after filtering.");

if (diagnostics[0].Status != "⚠ Check" || diagnostics[1].Status != "✓ Ready")
    throw new Exception("The displayed status must follow each check's result.");
if (mismatch.Rows.Any())
    throw new Exception("A status-only reply must have no permission rows.");

#if WINDOWS
if (args is ["--screenshot", var previewPath])
    File.WriteAllText(previewPath + ".passed", "Protocol and WPF checks completed");
#endif
