import AppKit
import ApplicationServices
import ServiceManagement

struct Permissions {
  var capture = false
  var accessibility = false
  var input = false

  var ready: Bool { capture && accessibility && input }

  static func check() -> Self {
    Self(
      capture: CGPreflightScreenCaptureAccess(),
      accessibility: AXIsProcessTrusted(),
      input: CGPreflightPostEventAccess())
  }

  static func request() {
    let state = check()
    if !state.capture { CGRequestScreenCaptureAccess() }
    if !state.accessibility {
      let prompt = kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String
      AXIsProcessTrustedWithOptions([prompt: true] as CFDictionary)
    } else if !state.input {
      CGRequestPostEventAccess()
    }
  }
}

enum Login {
  static var enabled: Bool { SMAppService.mainApp.status == .enabled }

  static func set(_ enabled: Bool) throws {
    let service = SMAppService.mainApp
    if enabled {
      if service.status == .requiresApproval {
        SMAppService.openSystemSettingsLoginItems()
      } else if service.status != .enabled {
        try service.register()
      }
    } else if service.status != .notRegistered {
      try service.unregister()
    }
  }
}
