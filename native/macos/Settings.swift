import SwiftUI

struct SettingsPanel: View {
  @ObservedObject var model: Model
  @State private var confirmForget = false
  private let teal = Color(red: 0.06, green: 0.51, blue: 0.43)

  var body: some View {
    VStack(alignment: .leading, spacing: 18) {
      HStack(spacing: 12) {
        Image(systemName: "desktopcomputer")
          .font(.system(size: 24, weight: .medium))
          .foregroundStyle(.white).frame(width: 48, height: 48)
          .background(teal.gradient, in: RoundedRectangle(cornerRadius: 12))
        VStack(alignment: .leading, spacing: 4) {
          Text("Relaydesk Agent").font(.title2.bold())
          Text(verbatim: model.status).foregroundStyle(.secondary)
            .lineLimit(2).fixedSize(horizontal: false, vertical: true)
        }
        Spacer()
      }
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
            Picker("Desktop mode", selection: $model.profile.mode) {
              Text("Managed desktop apps").tag(DesktopMode.managed)
              Text("Desktop apps").tag(DesktopMode.desktop)
            }.labelsHidden().pickerStyle(.segmented)
          }
        }
        .textFieldStyle(.roundedBorder)
        .padding(12)
      }
      .disabled(model.worker != nil)
      GroupBox {
        VStack(alignment: .leading, spacing: 10) {
          Text("Desktop permissions").font(.headline)
          Text(
            model.profile.mode == .managed
              ? "Approve apps in the console. The server and OpenAI receive the selected window and launcher."
              : "All detected apps are available. Starting clears managed approvals. The server and OpenAI receive full-screen screenshots."
          )
          .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
          Divider()
          ForEach(model.checks.keys.sorted(), id: \.self) { label in
            HStack {
              let ok = model.checks[label] == true
              Image(systemName: ok ? "checkmark.circle.fill" : "exclamationmark.triangle.fill")
                .foregroundStyle(ok ? teal : .orange)
              Text(verbatim: label)
              Spacer()
              Text(ok ? "Ready" : "Needs attention").foregroundStyle(.secondary)
            }
          }
          HStack {
            Button("Request permissions") {
              Permissions.request()
              model.launch(.checks)
            }
            Button("Recheck") { model.launch(.checks) }
          }
          Text("After changes in Privacy & Security, quit and reopen Relaydesk.")
            .font(.callout).foregroundStyle(.secondary)
        }
        .padding(12).frame(maxWidth: .infinity, alignment: .leading)
      }
      .disabled(model.worker != nil)
      Toggle(
        "Open and run saved settings at login",
        isOn: Binding(get: { model.login }, set: model.setLogin)
      )
      .disabled(model.worker != nil || model.saved == nil)
      Divider()
      HStack {
        Button("Forget…") { confirmForget = true }
          .disabled(model.saved == nil || model.worker != nil)
          .alert("Remove this computer’s saved settings?", isPresented: $confirmForget) {
            Button("Forget", role: .destructive) { model.launch(.forget) }
            Button("Cancel", role: .cancel) {}
          } message: {
            Text("To revoke the token, disable this computer in the console.")
          }
        Spacer()
        Button("Verify and save") { model.launch(.verify) }
          .disabled(!model.canVerify || model.worker != nil)
        Button(model.running ? "Stop agent" : "Start agent") {
          if model.running { model.stop() } else { model.launch(.start) }
        }
        .buttonStyle(.borderedProminent)
        .disabled(model.stopping || (!model.running && !model.canStart))
      }.controlSize(.large)
    }
    .padding(24)
    .frame(width: 550)
    .background(Color(nsColor: .windowBackgroundColor))
    .tint(teal)
  }
}
