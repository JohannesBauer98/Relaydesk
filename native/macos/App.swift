import SwiftUI

final class Delegate: NSObject, NSApplicationDelegate {
  private let model = Model()
  private var window: NSWindow!
  private var item: NSStatusItem!
  private var lock: Int32 = -1

  func applicationDidFinishLaunching(_ notification: Notification) {
    let path = FileManager.default.temporaryDirectory.appendingPathComponent(
      "com.relaydesk.agent.lock")
    lock = open(path.path, O_RDWR | O_CREAT | O_NOFOLLOW | O_CLOEXEC, 0o600)
    guard lock >= 0, flock(lock, LOCK_EX | LOCK_NB) == 0 else {
      let others = NSRunningApplication.runningApplications(
        withBundleIdentifier: "com.relaydesk.agent")
      others.first(where: { $0 != NSRunningApplication.current })?.activate(options: [])
      NSApp.terminate(nil)
      return
    }
    signal(SIGPIPE, SIG_IGN)
    let controller = NSHostingController(rootView: SettingsPanel(model: model))
    window = NSWindow(contentViewController: controller)
    window.styleMask = [.titled, .closable, .miniaturizable]
    window.title = "Relaydesk Agent"
    window.isReleasedWhenClosed = false
    window.center()
    item = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
    let icon = Brand.logo?.copy() as? NSImage
    icon?.size = NSSize(width: 18, height: 18)
    icon?.isTemplate = true
    icon?.accessibilityDescription = "Relaydesk"
    item.button?.image = icon
    let menu = NSMenu()
    menu.addItem(withTitle: "Show Relaydesk", action: #selector(show), keyEquivalent: "").target =
      self
    menu.addItem(withTitle: "Stop agent", action: #selector(stop), keyEquivalent: "").target = self
    menu.addItem(.separator())
    menu.addItem(
      withTitle: "Quit Relaydesk", action: #selector(NSApp.terminate(_:)), keyEquivalent: "q")
    item.menu = menu
    // AppKit dispatches standard editing shortcuts through the main menu.
    let bar = NSMenu()
    let appMenu = NSMenu()
    appMenu.addItem(
      withTitle: "Quit Relaydesk", action: #selector(NSApp.terminate(_:)), keyEquivalent: "q")
    bar.addItem(withTitle: "Relaydesk", action: nil, keyEquivalent: "").submenu = appMenu
    let edit = NSMenu(title: "Edit")
    for (title, action, key) in [
      ("Cut", #selector(NSText.cut(_:)), "x"),
      ("Copy", #selector(NSText.copy(_:)), "c"),
      ("Paste", #selector(NSText.paste(_:)), "v"),
      ("Select All", #selector(NSText.selectAll(_:)), "a"),
    ] {
      edit.addItem(withTitle: title, action: action, keyEquivalent: key)
    }
    bar.addItem(withTitle: "Edit", action: nil, keyEquivalent: "").submenu = edit
    NSApp.mainMenu = bar
    model.login = Login.enabled
    show()
    model.launch(.load)
  }

  @objc func stop() { model.stop() }
  @objc func show() {
    NSApp.activate(ignoringOtherApps: true)
    window.makeKeyAndOrderFront(nil)
  }
  func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows: Bool) -> Bool {
    show()
    return true
  }
  func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
    guard model.worker != nil else { return .terminateNow }
    model.deferredQuit = true
    model.stop()
    return .terminateLater
  }
}

@main
struct RelaydeskApp {
  @MainActor static func main() {
    let app = NSApplication.shared
    let delegate = Delegate()
    app.delegate = delegate
    app.setActivationPolicy(.regular)
    withExtendedLifetime(delegate) { app.run() }
  }
}
