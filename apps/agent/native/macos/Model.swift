import SwiftUI

final class Model: ObservableObject {
  private let defaults: UserDefaults
  var visibilityChanged: (() -> Void)?
  @Published var showDock: Bool {
    didSet {
      defaults.set(showDock, forKey: "showDock")
      visibilityChanged?()
    }
  }
  @Published var showMenuBar: Bool {
    didSet {
      defaults.set(showMenuBar, forKey: "showMenuBar")
      visibilityChanged?()
    }
  }

  init(defaults: UserDefaults = .standard) {
    self.defaults = defaults
    showDock = defaults.object(forKey: "showDock") as? Bool ?? true
    showMenuBar = defaults.object(forKey: "showMenuBar") as? Bool ?? true
  }

  @Published var apps: [LocalApp] = []
  @Published var accessBusy = false
  @Published var accessStatus = ""
  var canEditApps: Bool {
    saved == profile && token.isEmpty && profile.mode == .managed && (worker == nil || running)
  }

  func access(_ app: LocalApp? = nil) {
    guard canEditApps && !accessBusy else { return }
    accessBusy = true
    accessStatus = app == nil ? "Finding supported apps…" : "Updating access…"
    var received: Update?
    let request = AccessRequest(revision: revision, path: app?.path, allow: app.map { !$0.allowed })
    do {
      try Worker(.apps).run(request: request, mode: profile.mode, revision: revision) { event in
        received = event
      } finished: { [self] success in
        accessBusy = false
        guard revision == request.revision else { return }
        if success, let allowed = received?.allowed {
          apps = apps.map { LocalApp(name: $0.name, path: $0.path, allowed: allowed.contains($0.path)) }
          accessStatus = "Changes are saved on this Mac."
          return
        }
        guard success, let entries = received?.apps else {
          apps = []
          accessStatus = received?.status ?? "Cannot read app access. Try again."
          return
        }
        apps = entries
        accessStatus = entries.isEmpty ? "No supported apps found." : "Changes are saved on this Mac."
      }
    } catch {
      accessBusy = false
      accessStatus = "Cannot launch the agent helper."
    }
  }

  @Published var profile = Profile()
  @Published var token = ""
  @Published var saved: Profile?
  private var revision = ""
  @Published var status = "Connect this Mac to your console."
  @Published var checks: [String: Bool] = [:]
  @Published var login = false
  @Published var worker: Worker?
  @Published var stopping = false
  var deferredQuit = false

  var canStart: Bool { saved == profile && token.isEmpty && worker == nil }
  var running: Bool { worker?.action == .start }
  var canVerify: Bool {
    !profile.url.isEmpty && (!token.isEmpty || saved?.url == profile.url)
  }

  func setLogin(_ enabled: Bool) {
    do { try Login.set(enabled) } catch {
      status = "Check the app signature and Login Items in System Settings."
    }
    login = Login.enabled
    if enabled && !login { status = "Allow Relaydesk in System Settings → General → Login Items." }
  }

  @Published var exporting = false

  func exportDiagnostics() {
    guard !exporting else { return }
    exporting = true
    let helper = Worker(.diagnostics)
    var preview: Update?
    do {
      try helper.run(request: nil, mode: profile.mode, revision: "") { preview = $0 }
        finished: { [self] success in
          defer { exporting = false }
          guard success, let reply = preview, let encoded = reply.archive,
            let data = Data(base64Encoded: encoded) else {
              status = "Cannot read diagnostics. Check the helper."
              return
          }
          let picker = NSSavePanel()
          picker.nameFieldStringValue = ((reply.filename ?? "Relaydesk.zip") as NSString).lastPathComponent
          picker.message = reply.status
          guard picker.runModal() == .OK, let url = picker.url else { return }
          do { try data.write(to: url, options: .atomic) }
          catch { status = "Cannot save diagnostics. Check the destination." }
        }
    } catch {
      exporting = false
      status = "Cannot launch the diagnostics helper."
    }
  }

  func stop() {
    guard running else { return }
    stopping = true
    status = "Stopping agent…"
    worker?.stop()
  }

  func launch(_ action: Action, startAfterCheck: Bool = false) {
    guard worker == nil && action != .apps && action != .diagnostics else { return }
    if action == .checks { checks = [:] }
    let next = Worker(action)
    worker = next
    status = [
      .load: "Reading Keychain…", .verify: "Verifying connection…",
      .start: "Starting agent…", .forget: "Removing saved settings…",
      .checks: "Checking desktop permissions…",
    ][action]!
    let request = action == .verify ? Request(profile, token: token) : nil
    var received: Update?
    do {
      try next.run(request: request, mode: profile.mode, revision: revision) { [self] event in
        received = event
        if !stopping { status = event.status }
      } finished: { [self] success in
        worker = nil
        stopping = false
        if deferredQuit {
          NSApp.reply(toApplicationShouldTerminate: true)
          return
        }
        guard let event = received else {
          status = "Agent unavailable. Check the installation."
          return
        }
        guard success else {
          status = event.status
          return
        }
        switch action {
        case .apps, .diagnostics: break
        case .load, .verify:
          apps = []
          accessStatus = ""
          saved = event.profile
          revision = event.revision ?? ""
          profile = saved ?? Profile()
          token = ""
          if action == .load {
            launch(.checks, startAfterCheck: login && canStart)
          }
        case .checks:
          checks = event.checks ?? [:]
          if startAfterCheck && canStart { launch(.start) }
        case .forget:
          apps = []
          accessStatus = ""
          profile = Profile()
          saved = nil
          revision = ""
          token = ""
          if login { setLogin(false) }
        case .start:
          status = event.status
        }
      }
    } catch {
      worker = nil
      status = "Cannot launch the agent helper. Reinstall Relaydesk."
    }
  }
}
