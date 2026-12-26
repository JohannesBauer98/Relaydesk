import Foundation

enum DesktopMode: String, Codable {
  case managed, desktop
}

struct Profile: Codable, Equatable {
  var url = ""
  var mode: DesktopMode = .managed
}

struct Request: Encodable {
  let url: String
  let token: String
  let mode: DesktopMode

  init(_ profile: Profile, token: String) {
    url = profile.url
    mode = profile.mode
    self.token = token
  }
}

struct LocalApp: Decodable, Identifiable {
  let name: String
  let path: String
  let allowed: Bool
  var id: String { path }
}

struct AccessRequest: Encodable {
  let revision: String
  let path: String?
  let allow: Bool?
}

struct Update: Decodable {
  let apps: [LocalApp]?
  let allowed: [String]?
  let status: String
  let profile: Profile?
  let revision: String?
  let checks: [String: Bool]?
}

enum Action: String {
  case load, verify, start, forget, checks, apps
}

// The helper receives secrets only through its private stdin. No shell, flags
// from the user, inherited terminal or temporary credential files.
final class Worker {
  let action: Action
  private let input = Pipe()
  private let process = Process()

  private let failureDirectory: URL

  init(_ action: Action, failureDirectory: URL = FileManager.default.homeDirectoryForCurrentUser) {
    self.action = action
    self.failureDirectory = failureDirectory
  }

  private func recordFailure(_ code: Int32) {
    let path = failureDirectory
      .appendingPathComponent(".relaydesk-helper-failure")
    try? String(code).write(to: path, atomically: true, encoding: .utf8)
  }

  func stop() {
    try? input.fileHandleForWriting.close()
  }

  func run(
    request: (any Encodable)?, mode: DesktopMode, revision: String, update: @escaping (Update) -> Void,
    finished: @escaping (Bool) -> Void
  ) throws {
    let data = try request.map { try JSONEncoder().encode($0) + Data([10]) }
    guard (data?.count ?? 0) <= 16384 else { throw CocoaError(.fileWriteOutOfSpace) }
    let output = Pipe()
    process.executableURL = Bundle.main.resourceURL?.appendingPathComponent(
      "worker/relaydesk-worker")
    process.arguments = action == .start ? [action.rawValue, mode.rawValue, revision] : [action.rawValue]
    process.standardInput = input
    process.standardOutput = output
    process.standardError = FileHandle.nullDevice
    do { try process.run() } catch {
      recordFailure(255)
      throw error
    }
    DispatchQueue.global(qos: .userInitiated).async { [self] in
      var valid = true
      if let data {
        do { try input.fileHandleForWriting.write(contentsOf: data) } catch { valid = false }
      }
      if action != .start { stop() }
      var buffer = Data()
      while true {
        let part = output.fileHandleForReading.availableData
        if part.isEmpty { break }
        buffer.append(part)
        while let newline = buffer.firstIndex(of: 10) {
          let line = buffer[..<newline]
          buffer.removeSubrange(...newline)
          guard let event = try? JSONDecoder().decode(Update.self, from: line) else {
            valid = false
            stop()
            continue
          }
          DispatchQueue.main.async { update(event) }
        }
        if buffer.count > (action == .apps ? 1048576 : 65536) {
          valid = false
          stop()
          buffer.removeAll()
        }
      }
      process.waitUntilExit()
      if process.terminationStatus > 1 || !valid || !buffer.isEmpty {
        recordFailure(process.terminationStatus)
      }
      let success = valid && buffer.isEmpty && process.terminationStatus == 0
      DispatchQueue.main.async { finished(success) }
    }
  }
}
