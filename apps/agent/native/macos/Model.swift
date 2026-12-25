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

  func stop() {
    guard running else { return }
    stopping = true
    status = "Stopping agent…"
    worker?.stop()
  }

  // App access has a separate request payload and may run alongside the agent.
  // Only these commands can own the foreground worker.
  enum Launch {
    case load, verify, start, forget, checks

    var command: (action: Action, status: String) {
      switch self {
      case .load: return (.load, "Reading Keychain…")
      case .verify: return (.verify, "Verifying connection…")
      case .start: return (.start, "Starting agent…")
      case .forget: return (.forget, "Removing saved settings…")
      case .checks: return (.checks, "Checking desktop permissions…")
      }
    }
  }

  func launch(_ action: Launch, startAfterCheck: Bool = false) {
    guard worker == nil else { return }
    if action == .checks { checks = [:] }
    let command = action.command
    let next = Worker(command.action)
    worker = next
    status = command.status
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
