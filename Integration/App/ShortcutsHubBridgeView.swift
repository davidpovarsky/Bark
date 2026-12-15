import SwiftUI
import UIKit
import iTorahShortcutsKit

/// Host management sheet inside the Shortcuts tab for ChatGPT MCP pairing and Bridge diagnostics.
struct ShortcutsHubBridgeView: View {
    @State private var deviceKeyPresent = false
    @State private var mcpCode: MCPPairingCode?
    @State private var mcpURL: String = ITorahPairingClient.endpoint + "/mcp"
    @State private var statusBanner: String?
    @State private var busy = false

    private static let expiredCodeStatus = "תוקף קוד החיבור פג. אפשר ליצור קוד חדש."

    var body: some View {
        List {
            Section("חיבור לשרת Oracle ול־ChatGPT MCP") {
                LabeledContent("מצב מכשיר", value: deviceKeyPresent ? "מצומד ופעיל" : "ממתין לצימוד")
                HStack {
                    VStack(alignment: .leading, spacing: 4) {
                        Text("כתובת שרת MCP")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                        Text(mcpURL)
                            .font(.caption.monospaced())
                            .textSelection(.enabled)
                    }
                    Spacer()
                    Button("העתק") {
                        UIPasteboard.general.string = mcpURL
                        statusBanner = "כתובת ה-MCP הועתקה ללוח."
                    }
                    .buttonStyle(.bordered)
                }

                Button {
                    Task { await requestMCPCode() }
                } label: {
                    Label(busy ? "מנפיק קוד..." : "צור קוד חיבור ל-ChatGPT", systemImage: "key.radiowaves.forward")
                }
                .disabled(!deviceKeyPresent || busy)

                if let code = mcpCode, code.isValid(at: .now) {
                    HStack {
                        Text(code.value)
                            .font(.title2.monospaced().bold())
                        Spacer()
                        Button("העתק קוד") {
                            guard mcpCode == code, code.isValid(at: .now) else { return }
                            UIPasteboard.general.string = code.value
                            statusBanner = "קוד החיבור הועתק ללוח."
                        }
                        .buttonStyle(.borderedProminent)
                    }
                    .padding(.vertical, 4)
                }

                if let statusBanner {
                    Text(statusBanner)
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
            }

            Section("סנכרון וגשר Shortcuts") {
                Button {
                    Task {
                        await ITorahBridgeRelay.drainInbox()
                        statusBanner = "תיבת הבקשות הנכנסות נסרקה."
                    }
                } label: {
                    Label("סרוק בקשות נכנסות", systemImage: "tray.and.arrow.down")
                }
                Text("באוטומציה של Apple Shortcuts עבור אפליקציה זו, ניתן לבחור בפעולה iTorah Bridge (Receive -> Run Shortcut -> Complete) או ב-Get My Shortcuts -> Upload Shortcuts to iTorah Hub.")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            }

            Section("אבחון iTorahShortcutsKit") {
                NavigationLink("פתח יומן ובדיקות Bridge") {
                    BridgeDiagnosticsView()
                        .navigationTitle("Bridge Diagnostics")
                }
            }
        }
        .task {
            deviceKeyPresent = await ITorahBridgeRelay.resolveDeviceKey() != nil
            await ITorahBridgeRelay.drainInbox()
        }
        .task(id: mcpCode?.expiresAt) {
            guard let deadline = mcpCode?.expiresAt else { return }
            do {
                try await ContinuousClock().sleep(until: deadline)
            } catch {
                return
            }
            guard !Task.isCancelled, mcpCode?.expiresAt == deadline else { return }
            mcpCode = nil
            statusBanner = Self.expiredCodeStatus
        }
    }

    @MainActor
    private func requestMCPCode() async {
        guard !busy else { return }
        busy = true
        defer { busy = false }
        do {
            let requestedAt = ContinuousClock.now
            let response = try await ITorahBridgeRelay.shared.requestMCPCode()
            mcpURL = response.mcpURL
            let code = MCPPairingCode(
                value: response.code, requestedAt: requestedAt, validFor: response.expiresIn
            )
            if code.isValid(at: .now) {
                mcpCode = code
                statusBanner = "הזן את הקוד במסך ה-OAuth של ChatGPT."
            } else {
                mcpCode = nil
                statusBanner = Self.expiredCodeStatus
            }
        } catch {
            statusBanner = error.localizedDescription
        }
    }
}

private struct MCPPairingCode: Equatable {
    let value: String
    let expiresAt: ContinuousClock.Instant

    init(value: String, requestedAt: ContinuousClock.Instant, validFor seconds: Int) {
        self.value = value
        // The server creates the code during the request. Starting at send time
        // keeps the local deadline conservative even when the response is delayed.
        expiresAt = requestedAt.advanced(by: .seconds(seconds))
    }

    func isValid(at instant: ContinuousClock.Instant) -> Bool {
        instant < expiresAt
    }
}
