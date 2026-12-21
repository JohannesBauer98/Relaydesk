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

  func launch(_ action: Action, startAfterCheck: Bool = false) {
    guard worker == nil else { return }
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
        case .load, .verify:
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
      status = "Cannot launch the bundled worker. Reinstall Relaydesk."
    }
  }
}
