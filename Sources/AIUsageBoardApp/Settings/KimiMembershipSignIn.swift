import SwiftUI
import AIUsageBoardCore

struct KimiMembershipSignIn: View {
    let script: URL
    let apiKey: String
    let language: AppLanguage
    let onSuccess: () -> Void

    private enum Phase { case idle, signingIn, ready, failed }
    @State private var phase = Phase.idle

    static func bundledScript(for path: String) -> URL? {
        let file = URL(fileURLWithPath: path)
        guard file.lastPathComponent == "kimi-usage-plugin.py" else { return nil }
        let bundled = Bundle.main.url(forResource: "kimi-usage-plugin", withExtension: "py", subdirectory: "Plugins")
        let script = bundled ?? URL(fileURLWithPath: FileManager.default.currentDirectoryPath)
            .appendingPathComponent("Resources/BundledPlugins/kimi-usage-plugin.py")
        return file.resolvingSymlinksInPath() == script.resolvingSymlinksInPath() ? script : nil
    }

    var body: some View {
        SettingsRow(label: language == .en ? "Shared monthly usage" : "共享月用量", hint: hint) {
            Button(language == .en ? "Sign in to Kimi" : "登录 Kimi") {
                phase = .signingIn
                Task {
                    let success = await Self.signIn(script: script, apiKey: apiKey)
                    phase = success ? .ready : .failed
                    if success { onSuccess() }
                }
            }
            .disabled(phase == .signingIn || apiKey.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
        }
    }

    private var hint: String {
        let english = language == .en
        switch phase {
        case .idle:
            return english ? "If your key omits monthly usage, sign in with the same account. Chrome renews the session in the background."
                : "若 Key 未提供月用量，请在专用 Chrome 窗口登录同一账号。登录后会在后台自动续期。"
        case .signingIn:
            return english ? "Close the dedicated window when your usage appears to verify the account."
                : "看到会员用量后关闭专用窗口，应用会自动核对账号。"
        case .ready:
            return english ? "Account verified. Monthly usage will refresh automatically." : "账号已验证，共享月用量会自动更新。"
        case .failed:
            return english ? "Could not verify usage. Check Chrome, your connection and the account for this key."
                : "未能验证月用量，请检查 Chrome、网络以及登录账号是否与 Key 一致。"
        }
    }

    private static func signIn(script: URL, apiKey: String) async -> Bool {
        await Task.detached(priority: .userInitiated) {
            let process = Process()
            process.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
            process.arguments = ["-B", script.path, "--sign-in"]
            let input = Pipe()
            process.standardInput = input
            process.standardOutput = FileHandle.nullDevice
            process.standardError = FileHandle.nullDevice
            do {
                try process.run()
                try input.fileHandleForWriting.write(contentsOf: Data(apiKey.utf8))
                try input.fileHandleForWriting.close()
                process.waitUntilExit()
                return process.terminationStatus == 0
            } catch {
                try? input.fileHandleForWriting.close()
                return false
            }
        }.value
    }
}
