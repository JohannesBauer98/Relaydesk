import SwiftUI

enum Brand {
  static let logo = Bundle.main.url(forResource: "waypoints", withExtension: "png")
    .flatMap { NSImage(contentsOf: $0) }
}

private struct Card: GroupBoxStyle {
  @Environment(\.colorScheme) var scheme

  func makeBody(configuration: Configuration) -> some View {
    let shape = RoundedRectangle(cornerRadius: 12)
    return configuration.content
      .padding(5)
      .background(scheme == .dark ? Color(nsColor: .controlBackgroundColor) : .white, in: shape)
      .overlay(
        shape.stroke(
          scheme == .dark
            ? Color(nsColor: .separatorColor)
            : Color(red: 227 / 255, green: 229 / 255, blue: 236 / 255)))
  }
}

struct SettingsTabs: NSViewRepresentable {
  @Binding var selection: String
  let tint: Color
  private static let labels = ["General", "App access", "Permissions"]

  func makeNSView(context: Context) -> NSSegmentedControl {
    let control = NSSegmentedControl(
      labels: Self.labels, trackingMode: .selectOne, target: context.coordinator,
      action: #selector(Coordinator.selectTab))
    control.segmentDistribution = .fillEqually
    control.selectedSegmentBezelColor = NSColor(tint)
    control.setAccessibilityLabel("Settings")
    control.setContentHuggingPriority(.defaultLow, for: .horizontal)
    return control
  }

  func updateNSView(_ control: NSSegmentedControl, context: Context) {
    control.selectedSegment = Self.labels.firstIndex(of: selection) ?? 0
  }

  func makeCoordinator() -> Coordinator { Coordinator(selection: $selection) }

  final class Coordinator {
    @Binding var selection: String

    init(selection: Binding<String>) { _selection = selection }

    @objc func selectTab(_ sender: NSSegmentedControl) {
      guard sender.selectedSegment >= 0 else { return }
      if let label = sender.label(forSegment: sender.selectedSegment) { selection = label }
    }
  }
}

struct SettingsPanel: View {
  @ObservedObject var model: Model
  @State private var settingsError: Bool
  @State private(set) var tab: String
  @State private var search: String
  @State private var confirmForget: Bool
  @Environment(\.colorScheme) private var scheme
  private static let purple = Color(red: 102 / 255, green: 70 / 255, blue: 206 / 255)

  init(model: Model, tab: String = "General") {
    self.model = model
    _tab = State(initialValue: tab)
    _search = State(initialValue: "")
    _settingsError = State(initialValue: false)
    _confirmForget = State(initialValue: false)
  }

  static func appGroups(_ apps: [LocalApp], search: String) -> [(allowed: Bool, apps: [LocalApp])] {
    let matches = apps.filter { search.isEmpty || $0.name.localizedCaseInsensitiveContains(search) }
    return [true, false].compactMap { allowed in
      let group = matches.filter { $0.allowed == allowed }
        .sorted { $0.name.localizedCaseInsensitiveCompare($1.name) == .orderedAscending }
      return group.isEmpty ? nil : (allowed, group)
    }
  }

  private var accessPanel: some View {
    GroupBox {
      VStack(alignment: .leading, spacing: 10) {
        Text("Desktop mode").font(.headline)
        Picker("Desktop mode", selection: $model.profile.mode) {
          Text("Selected apps").tag(DesktopMode.managed)
          Text("Full desktop access").tag(DesktopMode.desktop)
        }.labelsHidden().pickerStyle(.segmented).disabled(model.worker != nil)
        if model.running {
          Text("Stop the agent to change desktop mode.").foregroundStyle(.secondary)
        }
        Divider()
        if model.profile.mode == .desktop {
          Label("Full desktop access", systemImage: "exclamationmark.triangle.fill")
            .font(.headline).foregroundStyle(.orange)
          Text(
            "The agent can control every app on this Mac. Full-screen screenshots are sent to the server and OpenAI."
          )
          .fixedSize(horizontal: false, vertical: true)
          if model.saved?.mode != .desktop {
            Text("Verify and save to clear the app list and enable full desktop access.")
              .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
          }
        } else if model.canEditApps {
          let allowed = model.apps.filter(\.allowed).count
          HStack {
            Text("App access").font(.headline)
            Spacer()
            Text("\(allowed) of 64 allowed").foregroundStyle(.secondary)
            Button {
              model.access()
            } label: {
              Image(systemName: "arrow.clockwise")
            }
            .accessibilityLabel("Refresh apps").disabled(model.accessBusy)
          }
          Text(
            "Workflows can use allowed apps on this Mac. Removing access can stop a running job."
          )
          .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
          TextField("Search supported apps", text: $search).textFieldStyle(.roundedBorder)
          ScrollView {
            LazyVStack(alignment: .leading) {
              let groups = Self.appGroups(model.apps, search: search)
              if groups.isEmpty && !search.isEmpty {
                Text("No matching apps").foregroundStyle(.secondary)
              }
              ForEach(groups, id: \.allowed) { group in
                Text(group.allowed ? "Allowed apps" : "Other apps")
                  .font(.subheadline.weight(.semibold))
                  .foregroundStyle(group.allowed && scheme == .light ? Self.purple : Color.secondary)
                  .padding(.top, 4).accessibilityAddTraits(.isHeader)
                ForEach(group.apps) { app in
                  HStack {
                    Image(nsImage: NSWorkspace.shared.icon(forFile: app.path)).resizable().frame(
                      width: 32, height: 32)
                    Toggle(isOn: Binding(get: { app.allowed }, set: { _ in model.access(app) })) {
                      Text(verbatim: app.name).frame(maxWidth: .infinity, alignment: .leading)
                    }.toggleStyle(.switch)
                      .disabled(model.accessBusy || (!app.allowed && allowed >= 64))
                  }.padding(.vertical, 4).help(app.path)
                  Divider()
                }
              }
            }
          }.frame(height: 285)
          Text(verbatim: model.accessStatus).foregroundStyle(.secondary)
        } else {
          Text("Enter your connection details in General, then verify and save to choose apps.")
            .fixedSize(horizontal: false, vertical: true)
        }
      }.padding(12).frame(maxWidth: .infinity, alignment: .leading)
    }.onAppear { if model.apps.isEmpty { model.access() } }
      .onChange(of: model.canEditApps) { ready in if ready { model.access() } }
  }

  var body: some View {
    VStack(alignment: .leading, spacing: 14) {
      HStack(spacing: 9) {
        if let logo = Brand.logo {
          Image(nsImage: logo).resizable().frame(width: 32, height: 32).accessibilityHidden(true)
        }
        Text("Relaydesk Agent").font(.system(size: 21, weight: .bold)).tracking(-0.6)
      }
      Text(verbatim: model.status)
        .fixedSize(horizontal: false, vertical: true)
        .fontWeight(.medium)
        .foregroundStyle(scheme == .dark ? Color.primary : Self.purple)
        .padding(12).frame(maxWidth: .infinity, alignment: .leading)
        .background(
          scheme == .dark ? Self.purple.opacity(0.3) : Color(red: 240 / 255, green: 236 / 255, blue: 1),
          in: RoundedRectangle(cornerRadius: 8))
      SettingsTabs(selection: $tab, tint: Self.purple)
      if tab == "General" {
        GroupBox {
          Grid(alignment: .leading, horizontalSpacing: 14, verticalSpacing: 12) {
            GridRow {
              Text("Console URL")
              TextField("https://relaydesk.example.com", text: $model.profile.url)
                .accessibilityLabel("Console URL")
            }
            GridRow {
              Text("Computer token")
              SecureField(
                model.saved?.url == model.profile.url && model.saved != nil
                  ? "Saved in Keychain" : "Paste from Computers", text: $model.token
              )
              .accessibilityLabel("Computer token")
            }
            GridRow {
              Text("Desktop mode")
              Text(model.profile.mode == .managed ? "Selected apps" : "Full desktop access")
              Button("App access") { tab = "App access" }
            }
          }
          .textFieldStyle(.roundedBorder)
          .padding(12)
        }
        .disabled(model.worker != nil)
        if model.profile.mode == .desktop {
          Text(
            "Full desktop control shares full-screen screenshots with OpenAI. Saving this mode clears app access."
          )
          .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
        }
      } else if tab == "App access" {
        accessPanel
      } else {
        GroupBox {
          VStack(alignment: .leading, spacing: 10) {
            HStack {
              Text("Desktop permissions").font(.headline)
              Spacer()
              Button("Recheck") { model.launch(.checks) }
                .disabled(model.worker != nil)
            }
            Text(
              model.profile.mode == .managed
                ? "Choose apps in App access. The server and OpenAI receive the selected window and launcher."
                : "Computer Use controls the full desktop directly. Saving clears managed approvals. The server and OpenAI receive full-screen screenshots."
            )
            .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            Divider()
            Grid(alignment: .leading, horizontalSpacing: 12, verticalSpacing: 6) {
              ForEach(model.checks.keys.sorted(), id: \.self) { label in
                GridRow {
                  let ok = model.checks[label] == true
                  HStack {
                    Image(
                      systemName: ok ? "checkmark.circle.fill" : "exclamationmark.triangle.fill"
                    )
                    .foregroundStyle(ok ? .green : .orange)
                    Text(verbatim: label)
                  }.frame(maxWidth: .infinity, alignment: .leading)
                  Text(ok ? "Ready" : "Needs attention").foregroundStyle(.secondary)
                  if let pane = PrivacyPane(check: label) {
                    Button {
                      settingsError = !NSWorkspace.shared.open(pane.url)
                    } label: {
                      HStack(spacing: 4) {
                        Text("Open Settings")
                        Image(systemName: "arrow.up.right")
                      }
                    }
                    .accessibilityLabel("Open Settings for " + label)
                    .help(
                      pane == .accessibility
                        ? "Privacy & Security → Accessibility"
                        : "Privacy & Security → Screen & System Audio Recording")
                  }
                }
                if label != model.checks.keys.max() { Divider() }
              }
            }
            .alert("Could not open System Settings", isPresented: $settingsError) {
              Button("OK", role: .cancel) {}
            } message: {
              Text(
                "In Privacy & Security, open Accessibility for control or Screen Recording for capture."
              )
            }
            Text("After changes in Privacy & Security, quit and reopen Relaydesk.")
              .font(.callout).foregroundStyle(.secondary)
          }
          .padding(12).frame(maxWidth: .infinity, alignment: .leading)
        }
        .buttonStyle(.bordered)
        .controlSize(.regular)
      }
      if tab == "General" {
        GroupBox {
          VStack(alignment: .leading, spacing: 10) {
            Text("Background activity").font(.headline)
            Toggle(
              "Open and run saved settings at login",
              isOn: Binding(get: { model.login }, set: model.setLogin)
            )
            .disabled(model.saved == nil || (model.worker != nil && !model.running))
            Divider()
            Toggle("Show in Dock", isOn: $model.showDock)
            Toggle("Show in menu bar", isOn: $model.showMenuBar)
            Text(
              "The agent keeps running when you close this window. To reopen it, launch Relaydesk Agent from Applications or Spotlight."
            )
            .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
          }.padding(12).frame(maxWidth: .infinity, alignment: .leading)
        }
      }
      Divider()
      HStack {
        if tab == "General" {
          Button("Forget…") { confirmForget = true }
            .disabled(model.saved == nil || model.worker != nil)
            .alert("Remove this computer’s saved settings?", isPresented: $confirmForget) {
              Button("Forget", role: .destructive) { model.launch(.forget) }
              Button("Cancel", role: .cancel) {}
            } message: {
              Text("To revoke the token, disable this computer in the console.")
            }
        }
        Spacer()
        if tab != "Permissions" {
          Button("Verify and save") { model.launch(.verify) }
            .disabled(!model.canVerify || model.worker != nil)
        }
        Button(model.running ? "Stop agent" : "Start agent") {
          if model.running { model.stop() } else { model.launch(.start) }
        }
        .buttonStyle(.borderedProminent)
        .disabled(model.stopping || (!model.running && !model.canStart))
      }.controlSize(.large)
    }
    .padding(24)
    .frame(width: 550)
    .background(
      scheme == .dark
        ? Color(nsColor: .windowBackgroundColor)
        : Color(red: 248 / 255, green: 249 / 255, blue: 251 / 255)
    )
    .groupBoxStyle(Card())
    .tint(Self.purple)
  }
}
