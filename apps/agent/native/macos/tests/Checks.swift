import SwiftUI

// This test-only type shadows ServiceManagement.SMAppService in the fixture
// executable. No login item is registered and System Settings stays closed.
final class SMAppService {
  enum Status { case enabled, requiresApproval, notRegistered }
  static let mainApp = SMAppService()
  var status = Status.notRegistered
  var requestedApproval = false
  var denied = false
  static func openSystemSettingsLoginItems() { mainApp.requestedApproval = true }
  func register() throws { status = .enabled }
  func unregister() throws {
    if denied { throw CocoaError(.fileWriteNoPermission) }
    status = .notRegistered
  }
}

final class FixtureApplication: NSApplication {
  var approvedQuit = false
  override func reply(toApplicationShouldTerminate shouldTerminate: Bool) {
    approvedQuit = shouldTerminate
  }
}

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
    let application = FixtureApplication.shared as! FixtureApplication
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
    let delegate = Delegate(model: fixture)
    let window = delegate.makeWindow()
    assert(!window.isVisible && !window.isReleasedWhenClosed && window.title == "Relaydesk Agent")
    assert(delegate.makeIcon()?.isTemplate == true)
    let menu = delegate.makeStatusMenu()
    assert(menu.items[0].action == #selector(Delegate.show))
    assert(menu.items[1].action == #selector(Delegate.stop))
    let edit = delegate.makeMainMenu().items[1].submenu!
    assert(edit.items.map(\.keyEquivalent) == ["x", "c", "v", "a"])
    assert(delegate.applicationShouldTerminate(application) == .terminateNow)
    fixture.launch(.start)
    waitFor { fixture.status == "Connected" }
    let response = delegate.applicationShouldTerminate(application)
    assert(response == .terminateLater && fixture.stopping)
    waitFor { application.approvedQuit }
    assert(fixture.worker == nil)
    fixture.deferredQuit = false
    delegate.stop()
    assert(!fixture.stopping)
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
    let service = SMAppService.mainApp
    service.status = .requiresApproval
    fixture.setLogin(true)
    assert(service.requestedApproval && !fixture.login && fixture.status.hasPrefix("Allow"))
    service.status = .notRegistered
    fixture.setLogin(true)
    assert(fixture.login && service.status == .enabled)
    service.denied = true
    fixture.setLogin(false)
    assert(fixture.login && fixture.status.hasPrefix("Check the app signature"))
    service.denied = false

    let root = Bundle.main.resourceURL!
    let executable = root.appendingPathComponent("worker/relaydesk-worker")
    let modeFile = executable.appendingPathExtension("mode")
    let marker = root.appendingPathComponent(".relaydesk-helper-failure")
    func scenario(_ mode: String) throws {
      try mode.write(to: modeFile, atomically: true, encoding: .utf8)
    }
    try scenario("saved")
    fixture.launch(.load)
    waitFor { fixture.status == "Connected" }
    assert(fixture.running && fixture.checks == ["Screen Recording": false])
    fixture.stop()
    waitFor { fixture.worker == nil }
    try scenario("forget")
    fixture.launch(.forget)
    waitFor { fixture.worker == nil }
    assert(fixture.saved == nil && !fixture.login && service.status == .notRegistered)
    fixture.profile = model.profile
    fixture.saved = fixture.profile
    fixture.apps = [LocalApp(name: "App", path: "/app", allowed: true)]
    try scenario("denied")
    fixture.access()
    waitFor { !fixture.accessBusy }
    assert(fixture.apps.isEmpty && fixture.accessStatus == "Access denied")
    try scenario("empty")
    fixture.launch(.checks)
    waitFor { fixture.worker == nil }
    assert(fixture.status.hasPrefix("Agent unavailable"))
    fixture.access()
    waitFor { !fixture.accessBusy }
    assert(fixture.accessStatus.hasPrefix("Cannot read app access"))
    try scenario("minimal")
    fixture.launch(.load)
    waitFor { fixture.worker == nil }
    assert(fixture.checks.isEmpty && fixture.canStart)
    let oversized = String(repeating: "a", count: 17000)
    fixture.access(LocalApp(name: "Large", path: oversized, allowed: false))
    assert(!fixture.accessBusy && fixture.accessStatus.hasPrefix("Cannot launch"))
    fixture.token = oversized
    fixture.launch(.verify)
    assert(fixture.worker == nil && fixture.status.hasPrefix("Cannot launch"))

    for mode in ["invalid", "overflow"] {
      try scenario(mode)
      var accepted: Bool?
      let helper = Worker(.checks, failureDirectory: root)
      try helper.run(request: nil, mode: .managed, revision: "",
        update: { _ in assertionFailure("Invalid output accepted") },
        finished: { accepted = $0 })
      waitFor { accepted != nil }
      assert(accepted == false && FileManager.default.fileExists(atPath: marker.path))
      try FileManager.default.removeItem(at: marker)
    }
    try FileManager.default.removeItem(at: modeFile)
    let blocked = executable.deletingLastPathComponent().appendingPathComponent("blocked")
    try FileManager.default.moveItem(at: executable, to: blocked)
    do {
      defer { try! FileManager.default.moveItem(at: blocked, to: executable) }
      let helper = Worker(.checks, failureDirectory: root)
      do {
        try helper.run(request: nil, mode: .managed, revision: "", update: { _ in }, finished: { _ in })
        assertionFailure("Missing helper launched")
      } catch {
        let code = try String(contentsOf: marker, encoding: .utf8)
        assert(code == "255")
      }
    }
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

    let initial = SettingsPanel(model: preview)
    assert(initial.tab == "General")
    preview.saved = Profile()
    preview.worker = Worker(.start)
    let running = NSHostingView(rootView: SettingsPanel(model: preview, tab: "App access"))
    running.setFrameSize(running.fittingSize)
    running.layoutSubtreeIfNeeded()
    assert(!preview.canEditApps && !preview.canStart && running.bounds.height > 0)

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
