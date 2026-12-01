import SwiftUI
import UIKit
import iTorahShortcutsKit

/// Host management sheet inside the Shortcuts tab for ChatGPT MCP pairing and Bridge diagnostics.
struct ShortcutsHubBridgeView: View {
    @State private var deviceKeyPresent = false
    @State private var mcpCode: String?
    @State private var mcpURL: String = ITorahPairingClient.endpoint + "/mcp"
    @State private var mcpExpiresIn: Int?
    @State private var statusBanner: String?
    @State private var busy = false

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

                if let mcpCode {
                    VStack(alignment: .leading, spacing: 6) {
                        HStack {
                            Text(mcpCode)
                                .font(.title2.monospaced().bold())
                                .textSelection(.enabled)
                            Spacer()
                            Button("העתק קוד") {
                                UIPasteboard.general.string = mcpCode
                                statusBanner = "קוד החיבור הועתק ללוח."
                            }
                            .buttonStyle(.borderedProminent)
                        }
                        if let mcpExpiresIn {
                            Text("תקף ל-\(mcpExpiresIn / 60) דקות במסך האישור של ChatGPT.")
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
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
    }

    @MainActor
    private func requestMCPCode() async {
        busy = true
        defer { busy = false }
        do {
            let response = try await ITorahBridgeRelay.shared.requestMCPCode()
            mcpCode = response.code
            mcpURL = response.mcpURL
            mcpExpiresIn = response.expiresIn
            statusBanner = "הזן את הקוד במסך ה-OAuth של ChatGPT."
        } catch {
            statusBanner = error.localizedDescription
        }
    }
}
