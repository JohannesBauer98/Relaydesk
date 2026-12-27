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

// Keep the app lifecycle offscreen. The real hosting controller and menus
// are constructed, but the fixture owns the event loop and all visibility.
final class NSWindow: AppKit.NSWindow {
  static var presentations = 0
  private var presented = false
  override var isVisible: Bool { presented }
  override func makeKeyAndOrderFront(_ sender: Any?) {
    Self.presentations += 1
    presented = true
  }
}

final class NSStatusItem {
  static let squareLength: CGFloat = 24
  var isVisible = false
  var menu: NSMenu?
  var button: NSButton? = nil
}

final class NSStatusBar {
  static let system = NSStatusBar()
  let item = NSStatusItem()
  func statusItem(withLength length: CGFloat) -> NSStatusItem {
    assert(length == NSStatusItem.squareLength)
    return item
  }
}

final class NSRunningApplication: NSObject {
  static let current = NSRunningApplication()
  static let other = NSRunningApplication()
  var activated = false
  static func runningApplications(withBundleIdentifier id: String) -> [NSRunningApplication] {
    assert(id == "com.relaydesk.agent")
    return [current, other]
  }
  func activate(options: [String]) { activated = true }
}

final class FixtureApplication: NSApplication {
  var policy = ActivationPolicy.prohibited
  var ran = false
  var terminated = false
  override func run() { ran = delegate is Delegate }
  override func terminate(_ sender: Any?) { terminated = true }
  override func activate(ignoringOtherApps flag: Bool) { assert(flag) }
  override func activationPolicy() -> ActivationPolicy { policy }
  override func setActivationPolicy(_ value: ActivationPolicy) -> Bool {
    policy = value
    return true
  }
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

  @MainActor static func checkLaunch(_ app: FixtureApplication, defaults: UserDefaults, root: URL) throws {
    RelaydeskApp.main()
    assert(app.ran && app.policy == .accessory)
    let notice = Notification(name: NSApplication.didFinishLaunchingNotification)
    let model = Model(defaults: defaults)
    let directory = root.appendingPathComponent("private-lock")
    let delegate = Delegate(model: model, lockDirectory: directory)
    // An unavailable lock must route activation to the existing instance.
    delegate.applicationDidFinishLaunching(notice)
    assert(app.terminated && NSRunningApplication.other.activated)
    assert(!NSRunningApplication.current.activated && model.worker == nil)
    try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: false)
    defer { try! FileManager.default.removeItem(at: directory) }
    app.terminated = false
    delegate.applicationDidFinishLaunching(notice)
    waitFor { model.worker == nil }
    assert(!app.terminated && model.checks == ["Screen Recording": false])
    assert(!NSStatusBar.system.item.isVisible && NSWindow.presentations == 1)
    model.showMenuBar = true
    model.showDock = true
    assert(NSStatusBar.system.item.isVisible && app.policy == .regular)
    assert(NSWindow.presentations == 2 && app.mainMenu?.items.count == 2)
    assert(delegate.applicationShouldHandleReopen(app, hasVisibleWindows: false))
    assert(NSWindow.presentations == 3)
  }

  @MainActor static func checkControls(_ defaults: UserDefaults, modeFile: URL) throws {
    let model = Model(defaults: defaults)
    model.profile.url = "https://relaydesk.example.com"
    model.token = "sample"
    Controls.target = model
    defer { Controls.clear() }
    let panel = NSHostingView(rootView: SettingsPanel(model: model))
    func layout() {
      panel.setFrameSize(panel.fittingSize)
      panel.layoutSubtreeIfNeeded()
    }
    func press(_ title: String) {
      layout()
      guard let action = Controls.actions[title] else { fatalError("Missing button: " + title) }
      action()
    }
    press("Verify and save")
    waitFor { model.worker == nil }
    assert(model.canStart)
    layout()
    Controls.login!.wrappedValue = true
    assert(model.login && Login.enabled)
    press("Start agent")
    waitFor { model.status == "Paused · Waiting for approval" }
    press("Stop agent")
    waitFor { model.worker == nil }
    assert(model.status == "Stopped")
    press("Forget…")
    press("Cancel")
    assert(model.saved != nil)
    press("App access")
    waitFor { layout(); return Controls.search != nil && !model.accessBusy }
    press("Refresh apps")
    waitFor { layout(); return Controls.access != nil && !model.accessBusy }
    assert(Controls.access!.wrappedValue)
    Controls.access!.wrappedValue = false
    waitFor { !model.accessBusy }
    assert(model.apps.first?.allowed == false)
    Controls.search!.wrappedValue = "unmatched"
    layout()
    model.token = "changed"
    layout()
    model.token = ""
    layout()
    waitFor { !model.accessBusy }
    assert(model.apps.first?.allowed == true)

    let permissions = NSHostingView(rootView: SettingsPanel(model: model, tab: "Permissions"))
    permissions.setFrameSize(permissions.fittingSize)
    permissions.layoutSubtreeIfNeeded()
    press("Recheck")
    waitFor { model.worker == nil }
    permissions.layoutSubtreeIfNeeded()
    press("Permissions")
    assert(NSWorkspace.shared.requested == PrivacyPane.screenRecording.url)
    permissions.layoutSubtreeIfNeeded()
    press("OK")
    try "forget".write(to: modeFile, atomically: true, encoding: .utf8)
    defer { try! FileManager.default.removeItem(at: modeFile) }
    let general = NSHostingView(rootView: SettingsPanel(model: model))
    general.setFrameSize(general.fittingSize)
    general.layoutSubtreeIfNeeded()
    press("Forget…")
    press("Forget")
    waitFor { model.worker == nil }
    assert(model.saved == nil && !Login.enabled)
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
    fixture.access()
    assert(!fixture.accessBusy && fixture.worker == nil)
    fixture.launch(.load)
    let loading = fixture.worker
    fixture.launch(.forget)
    assert(loading != nil && fixture.worker === loading)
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
    waitFor { fixture.status == "Paused · Waiting for approval" }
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
    waitFor { fixture.status == "Paused · Waiting for approval" }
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
    waitFor { fixture.status == "Paused · Waiting for approval" }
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
    try checkLaunch(application, defaults: defaults, root: root)
    let executable = root.appendingPathComponent("worker/relaydesk-worker")
    let modeFile = executable.appendingPathExtension("mode")
    let marker = root.appendingPathComponent(".relaydesk-helper-failure")
    func scenario(_ mode: String) throws {
      try mode.write(to: modeFile, atomically: true, encoding: .utf8)
    }
    try scenario("saved")
    fixture.launch(.load)
    waitFor { fixture.status == "Paused · Waiting for approval" }
    assert(fixture.running && fixture.checks == ["Screen Recording": false])
    fixture.stop()
    waitFor { fixture.worker == nil }
    try scenario("cleanup")
    fixture.launch(.start)
    waitFor { fixture.status == "Checking window for cleanup" }
    assert(fixture.running)
    fixture.stop()
    waitFor { fixture.worker == nil }
    try scenario("no-apps")
    fixture.access()
    waitFor { !fixture.accessBusy }
    assert(fixture.apps.isEmpty && fixture.accessStatus == "No supported apps found.")
    // A reply from the old registration must not repopulate the list after forget.
    try scenario("pending")
    fixture.access()
    waitFor { !FileManager.default.fileExists(atPath: modeFile.path) }
    try scenario("forget")
    fixture.launch(.forget)
    waitFor { fixture.worker == nil }
    assert(fixture.saved == nil && !fixture.login && service.status == .notRegistered)
    try scenario("release")
    waitFor { !fixture.accessBusy }
    assert(fixture.apps.isEmpty && fixture.accessStatus.isEmpty)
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

    let interrupted = Worker(.checks, failureDirectory: root)
    interrupted.stop()
    var acceptedWrite: Bool?
    try interrupted.run(request: ["check": true], mode: .managed, revision: "",
      update: { _ in }, finished: { acceptedWrite = $0 })
    waitFor { acceptedWrite != nil }
    assert(acceptedWrite == false && FileManager.default.fileExists(atPath: marker.path))
    try FileManager.default.removeItem(at: marker)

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
    let inventory = (1...65).map {
      LocalApp(name: "Reader \($0)", path: "/Reader\($0).app", allowed: $0 <= 64)
    }
    let last = SettingsPanel.appGroups(inventory, search: "Reader 65")
    assert(last.count == 1 && !last[0].allowed && last[0].apps[0].path == "/Reader65.app")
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
    control.selectedSegment = -1
    control.sendAction(control.action, to: control.target)
    assert(selected == "Permissions")

    // Exercise every tab offscreen without changing login items or opening System Settings.
    let preview = Model(defaults: defaults)
    let dark = NSHostingView(rootView: SettingsPanel(model: preview).environment(\.colorScheme, .dark))
    dark.setFrameSize(dark.fittingSize)
    dark.layoutSubtreeIfNeeded()
    assert(dark.bounds.width == 550 && dark.bounds.height > 0)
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

    selected = "Unknown"
    let fallback = NSHostingView(rootView: SettingsTabs(selection: selection, tint: .purple))
    fallback.setFrameSize(fallback.fittingSize)
    fallback.layoutSubtreeIfNeeded()
    assert(findControl(fallback)?.selectedSegment == 0)
    try checkControls(defaults, modeFile: modeFile)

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

// Capture the actions passed to real SwiftUI controls, scoped to one offscreen
// model. No Accessibility permission, synthetic mouse events or display needed.
@MainActor
private enum Controls {
  static weak var target: Model?
  static var actions: [String: () -> Void] = [:]
  static var search: Binding<String>?
  static var access: Binding<Bool>?
  static var login: Binding<Bool>?
  static func clear() {
    target = nil
    actions.removeAll()
    search = nil
    access = nil
    login = nil
  }
}

@MainActor
extension SettingsPanel {
  func Button(_ title: String, role: ButtonRole? = nil, action: @escaping () -> Void) -> some View {
    if model === Controls.target { Controls.actions[title] = action }
    return SwiftUI.Button(title, role: role, action: action)
  }

  func Button<Label: View>(action: @escaping () -> Void, @ViewBuilder label: () -> Label) -> some View {
    if model === Controls.target { Controls.actions[tab == "App access" ? "Refresh apps" : tab] = action }
    return SwiftUI.Button(action: action, label: label)
  }

  func TextField(_ title: String, text: Binding<String>) -> some View {
    if model === Controls.target && title == "Search supported apps" { Controls.search = text }
    return SwiftUI.TextField(title, text: text)
  }

  func Toggle<Label: View>(isOn: Binding<Bool>, @ViewBuilder label: () -> Label) -> some View {
    if model === Controls.target { Controls.access = isOn }
    return SwiftUI.Toggle(isOn: isOn, label: label)
  }

  func Toggle(_ title: String, isOn: Binding<Bool>) -> some View {
    if model === Controls.target && title.hasPrefix("Open and run") { Controls.login = isOn }
    return SwiftUI.Toggle(title, isOn: isOn)
  }
}

final class NSWorkspace {
  static let shared = NSWorkspace()
  var requested: URL?
  func icon(forFile path: String) -> NSImage { NSImage(size: NSSize(width: 32, height: 32)) }
  func open(_ url: URL) -> Bool {
    requested = url
    return false
  }
}

enum NSScreen {
  static var main: AppKit.NSScreen? { nil }
}
