import AppKit
import ServiceManagement

enum PrivacyPane: String {
  case accessibility = "Privacy_Accessibility"
  case screenRecording = "Privacy_ScreenCapture"

  init?(check: String) {
    switch check {
    // Posting events uses Accessibility. Input Monitoring is for listening.
    case "Accessibility", "Mouse and keyboard control": self = .accessibility
    case "Screen Recording": self = .screenRecording
    default: return nil
    }
  }

  var url: URL {
    URL(string: "x-apple.systempreferences:com.apple.settings.PrivacySecurity.extension?" + rawValue)!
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
