import SwiftUI

@main
struct Tests {
  static func waitFor(_ condition: () -> Bool) {
    let deadline = Date().addingTimeInterval(10)
    while !condition() {
      precondition(Date() < deadline, "Timed out waiting for fixture")
      RunLoop.current.run(until: Date().addingTimeInterval(0.01))
    }
  }

  @MainActor static func main() throws {
    assert(Brand.logo?.isValid == true)
    let suite = "relaydesk.tests." + UUID().uuidString
    let defaults = UserDefaults(suiteName: suite)!
    defer { defaults.removePersistentDomain(forName: suite) }
    let model = Model(defaults: defaults)
    assert(model.showDock && model.showMenuBar)
    var changes = 0
    model.visibilityChanged = { changes += 1 }
    model.showDock = false
    assert(!Model(defaults: defaults).showDock && Model(defaults: defaults).showMenuBar)
    model.showMenuBar = false
    assert(changes == 2 && !Model(defaults: defaults).showMenuBar)
    assert(!model.canVerify && !model.canStart)
    model.profile = Profile(
      url: "https://relaydesk.example.com")
    model.token = "sample"
    assert(model.canVerify && !model.canStart)
    let request = Request(model.profile, token: model.token)
    let data = try JSONEncoder().encode(request)
    let fields = try JSONSerialization.jsonObject(with: data) as! NSDictionary
    assert(
      fields.count == 3 && fields["mode"] as? String == "managed" && fields["url"] as? String == model.profile.url
        && fields["token"] as? String == "sample")
    let update = try JSONDecoder().decode(
      Update.self,
      from: Data(
        """
        {"status":"Saved","profile":{"url":"https://relaydesk.example.com","mode":"managed"}}
        """.utf8))
    let mismatch = try JSONDecoder().decode(
      Update.self, from: Data(#"{"status":"Incompatible agent version. Install the agent from this console."}"#.utf8))
    assert(mismatch.status.hasPrefix("Incompatible agent version") && mismatch.profile == nil)
    model.saved = update.profile
    model.token = ""
    assert(model.canStart && model.canVerify)
    model.profile.mode = .desktop
    assert(model.profile.mode.rawValue == "desktop")
    assert(!model.canStart && model.canVerify)
    model.profile.mode = .managed
    model.profile.url = "https://different.example.com"
    assert(!model.canStart && !model.canVerify)
    model.profile = model.saved!
    let privacy = "x-apple.systempreferences:com.apple.settings.PrivacySecurity.extension?Privacy_"
    for label in ["Accessibility", "Mouse and keyboard control"] {
      assert(PrivacyPane(check: label)?.url.absoluteString == privacy + "Accessibility")
    }
    assert(PrivacyPane(check: "Screen Recording")?.url.absoluteString == privacy + "ScreenCapture")
    assert(PrivacyPane(check: "Unlocked session") == nil)
    assert(PrivacyPane(check: "https://example.com") == nil)
    let fixture = Model()
    fixture.launch(.load)
    waitFor { fixture.worker == nil }
    assert(fixture.checks == ["Screen Recording": false] && !fixture.canStart)
    fixture.profile = model.profile
    fixture.token = "mismatch"
    fixture.launch(.verify)
    waitFor { fixture.worker == nil }
    assert(!fixture.canStart && fixture.saved == nil && fixture.status.hasPrefix("Incompatible agent version"))
    fixture.token = "sample"
    fixture.launch(.verify)
    waitFor { fixture.worker == nil }
    assert(fixture.canStart && fixture.status == "Verified")
    fixture.launch(.start)
    waitFor { fixture.status == "Connected" }
    fixture.access()
    waitFor { !fixture.accessBusy }
    assert(fixture.apps.first?.allowed == true && fixture.running)
    fixture.access(fixture.apps.first)
    waitFor { !fixture.accessBusy }
    assert(fixture.apps.first?.allowed == false && fixture.running)
    fixture.stop()
    waitFor { fixture.worker == nil }
    assert(fixture.status == "Stopped" && fixture.canStart)
    fixture.profile.mode = .desktop
    fixture.saved = fixture.profile
    fixture.launch(.start)
    waitFor { fixture.status == "Connected" }
    fixture.stop()
    waitFor { fixture.worker == nil }
    assert(fixture.status == "Stopped" && fixture.canStart)
    fixture.launch(.forget)
    waitFor { fixture.worker == nil }
    assert(fixture.status == "Permission refused" && fixture.saved != nil)
    print("macOS profile, permission and helper process tests passed")
    let sample = ["Calculator", "Notes", "Preview", "Safari", "TextEdit"].map {
      LocalApp(name: $0, path: ($0 == "Safari" ? "/Applications/" : "/System/Applications/") + $0 + ".app", allowed: $0 == "Safari")
    }
    let groups = SettingsPanel.appGroups(sample.reversed(), search: "")
    assert(groups.map(\.allowed) == [true, false])
    assert(groups[0].apps.map(\.name) == ["Safari"])
    assert(groups[1].apps.map(\.name) == ["Calculator", "Notes", "Preview", "TextEdit"])
    assert(SettingsPanel.appGroups(sample, search: "SAF").map(\.allowed) == [true])
    assert(SettingsPanel.appGroups(sample, search: "missing").isEmpty)
    _ = NSApplication.shared
    NSApp.appearance = NSAppearance(named: .aqua)
    var selected = "App access"
    let selection = Binding(get: { selected }, set: { selected = $0 })
    let tabs = NSHostingView(rootView: SettingsTabs(selection: selection, tint: .purple))
    tabs.setFrameSize(NSSize(width: 502, height: tabs.fittingSize.height))
    tabs.layoutSubtreeIfNeeded()
    func findControl(_ view: NSView) -> NSSegmentedControl? {
      if let control = view as? NSSegmentedControl { return control }
      return view.subviews.compactMap(findControl).first
    }
    let control = findControl(tabs)!
    assert(control.alignmentRect(forFrame: control.frame).width == tabs.bounds.width)
    assert(control.segmentDistribution == .fillEqually && control.selectedSegment == 1)
    control.selectedSegment = 2
    control.sendAction(control.action, to: control.target)
    assert(selected == "Permissions")

    // Exercise every tab offscreen without changing login items or opening System Settings.
    let preview = Model(defaults: defaults)
    preview.apps = sample
    preview.checks = ["Screen Recording": false, "Accessibility": true]
    for mode in [DesktopMode.managed, .desktop] {
      preview.profile.mode = mode
      preview.saved = preview.profile
      for tab in ["General", "App access", "Permissions"] {
        let panel = NSHostingView(rootView: SettingsPanel(model: preview, tab: tab))
        panel.setFrameSize(panel.fittingSize)
        panel.layoutSubtreeIfNeeded()
        assert(panel.bounds.width == 550 && panel.bounds.height > 0)
        assert(preview.worker == nil && !preview.accessBusy)
      }
    }

    guard CommandLine.arguments.count == 2 else { return }
    model.login = true
    if ProcessInfo.processInfo.environment["RELAYDESK_SAMPLE_MODE"] == "full" {
      model.profile.mode = .desktop
      model.saved = model.profile
    }
    model.status = "Verified and saved · Ready to start"
    model.checks = [
      "Screen Recording": true, "Accessibility": true, "Mouse and keyboard control": true,
      "Unlocked session": true,
    ]
    model.apps = sample
    model.accessStatus = "Changes are saved on this Mac."
    let view = NSHostingView(rootView: SettingsPanel(model: model, tab: "App access"))
    view.setFrameSize(view.fittingSize)
    view.layoutSubtreeIfNeeded()
    let bitmap = view.bitmapImageRepForCachingDisplay(in: view.bounds)!
    view.cacheDisplay(in: view.bounds, to: bitmap)
    try bitmap.representation(using: .png, properties: [:])!.write(
      to: URL(fileURLWithPath: CommandLine.arguments[1]))
  }
}
