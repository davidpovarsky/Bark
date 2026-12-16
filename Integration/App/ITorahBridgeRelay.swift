import AppIntents
import Foundation
import UniformTypeIdentifiers
import iTorahShortcutsKit

/// Relays incoming Oracle APNs bridge requests into iTorahShortcutsKit and posts
/// completed Shortcut results (including extracted .shortcut files/JSON) back to Oracle.
public actor ITorahBridgeRelay {
    public static let shared = ITorahBridgeRelay()
    public static let darwinIncomingName = "com.itorah.shortcuts.hub.bridgeIncoming"
    public static let appGroupFallback = "group.com.itorah.shortcuts.hub"
    public static var endpoint: String { ITorahPairingClient.endpoint }
    private static let maxTotalUploadBytes = 12 * 1024 * 1024
    public typealias SubmissionHandler = @Sendable (BridgeSubmission) async throws -> BridgeRequest
    private var hostSubmitHandler: SubmissionHandler?

    public func configureHostSubmitHandler(_ handler: @escaping SubmissionHandler) {
        self.hostSubmitHandler = handler
    }

    public struct IncomingEnvelope: Codable, Sendable {
        var id: String
        var action: String
        var shortcut_name: String?
        var shortcut_input: String?
        var delivery: String?
        var title: String?
        var subtitle: String?
        var body: String?
        var text: String?
        var json: String?
        var schedule_local: Bool?
    }

    struct Ledger: Codable {
        var serverToBridge: [String: String] = [:]
        var bridgeToServer: [String: String] = [:]
        var latestPendingServerRequestID: String?
    }

    struct UploadedFilePayload: Encodable {
        let filename: String
        let uti: String?
        let data_b64: String
    }

    struct BridgeResultPayload: Encodable {
        let device_key: String
        let request_id: String
        let bridge_request_id: String?
        let status: String
        let error: String?
        let text: String?
        let json: String?
        let urls: [String]
        let shortcut_name: String?
        let files: [UploadedFilePayload]
    }

    public struct MCPCodeResponse: Sendable {
        public let code: String
        public let expiresIn: Int
        public let mcpURL: String
    }

    private static func groupContainerURL() -> URL? {
        let groupID = (Bundle.main.infoDictionary?["iTorahShortcutsAppGroup"] as? String)
            .flatMap { $0.isEmpty ? nil : $0 } ?? appGroupFallback
        return FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: groupID)
    }

    private func inboxDirectory() -> URL? {
        guard let root = Self.groupContainerURL() else { return nil }
        let dir = root.appendingPathComponent("iTorahBridgeInbox", isDirectory: true)
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        return dir
    }

    private func ledgerURL() -> URL? {
        Self.groupContainerURL()?.appendingPathComponent("iTorahBridgeLedger.json")
    }

    private func loadLedger() -> Ledger {
        guard let url = ledgerURL(),
              let data = try? Data(contentsOf: url),
              let ledger = try? JSONDecoder().decode(Ledger.self, from: data) else {
            return Ledger()
        }
        return ledger
    }

    private func saveLedger(_ ledger: Ledger) {
        guard let url = ledgerURL(),
              let data = try? JSONEncoder().encode(ledger) else { return }
        try? data.write(to: url, options: .atomic)
    }

    @discardableResult
    public static func persistIncoming(from userInfo: [AnyHashable: Any]) -> IncomingEnvelope? {
        let rawObject: Any?
        if let jsonString = userInfo["itorah_bridge"] as? String,
           let data = jsonString.data(using: .utf8) {
            rawObject = try? JSONSerialization.jsonObject(with: data)
        } else if let dict = userInfo["itorah_bridge"] as? [String: Any] {
            rawObject = dict
        } else {
            return nil
        }
        guard let obj = rawObject,
              let normalizedData = try? JSONSerialization.data(withJSONObject: obj),
              let envelope = try? JSONDecoder().decode(IncomingEnvelope.self, from: normalizedData),
              !envelope.id.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            return nil
        }
        guard let root = groupContainerURL() else { return envelope }
        let dir = root.appendingPathComponent("iTorahBridgeInbox", isDirectory: true)
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let safeID = envelope.id.replacingOccurrences(of: "/", with: "_")
        let dest = dir.appendingPathComponent(safeID + ".json")
        if !FileManager.default.fileExists(atPath: dest.path) {
            try? normalizedData.write(to: dest, options: .atomic)
        }
        return envelope
    }

    public static func ingestIfPresent(userInfo: [AnyHashable: Any]) async {
        guard persistIncoming(from: userInfo) != nil else { return }
        await shared.drainInbox()
    }

    public static func drainInbox() async {
        await shared.drainInbox()
    }

    public func drainInbox() async {
        guard let inbox = inboxDirectory(),
              let items = try? FileManager.default.contentsOfDirectory(
                  at: inbox,
                  includingPropertiesForKeys: [.creationDateKey],
                  options: .skipsHiddenFiles
              ) else { return }

        var ledger = loadLedger()
        let sorted = items
            .filter { $0.pathExtension == "json" }
            .sorted { $0.lastPathComponent < $1.lastPathComponent }

        for fileURL in sorted {
            guard let data = try? Data(contentsOf: fileURL),
                  let envelope = try? JSONDecoder().decode(IncomingEnvelope.self, from: data) else {
                try? FileManager.default.removeItem(at: fileURL)
                continue
            }
            if ledger.serverToBridge[envelope.id] != nil {
                try? FileManager.default.removeItem(at: fileURL)
                continue
            }

            ledger.latestPendingServerRequestID = envelope.id
            if envelope.schedule_local == false {
                ledger.serverToBridge[envelope.id] = "direct:" + envelope.id
                saveLedger(ledger)
                try? FileManager.default.removeItem(at: fileURL)
                continue
            }

            var payload = BridgePayload()
            payload.text = envelope.text
            payload.json = envelope.json

            let inputKind = envelope.shortcut_input.flatMap { BridgeShortcutInputKind(rawValue: $0) } ?? .request
            let route: BridgeShortcutRoute? = envelope.shortcut_name.flatMap {
                let trimmed = $0.trimmingCharacters(in: .whitespacesAndNewlines)
                return trimmed.isEmpty ? nil : BridgeShortcutRoute(name: trimmed, input: inputKind)
            }
            let delivery: BridgeDelivery = envelope.delivery.flatMap { BridgeDelivery(rawValue: $0) } ?? .visible

            let draft = BridgeSubmission(
                action: envelope.action,
                title: envelope.title ?? "iTorah Bridge",
                subtitle: envelope.subtitle ?? "",
                body: envelope.body ?? "Server request \(envelope.id)",
                agent: "iTorah",
                delivery: delivery,
                sound: false,
                delay: 0.25,
                shortcutRoute: route,
                payload: payload
            )

            do {
                let row: BridgeRequest
                if let hostSubmitHandler {
                    row = try await hostSubmitHandler(draft)
                } else {
                    #if !SWIFT_PACKAGE
                    row = try await iTorahHostBridge.submit(draft)
                    #else
                    throw BridgeFailure.notification("Host bridge submit handler not configured")
                    #endif
                }
                ledger.serverToBridge[envelope.id] = row.id
                ledger.bridgeToServer[row.id] = envelope.id
                saveLedger(ledger)
                try? FileManager.default.removeItem(at: fileURL)
                await iTorahBridge.shared.recordDiagnostic("Relay queued server request \(envelope.id) -> \(row.id)")
            } catch {
                saveLedger(ledger)
                await iTorahBridge.shared.recordDiagnostic("Relay submit failed for \(envelope.id): \(error.localizedDescription)")
            }
        }
    }

    public static func resolveDeviceKey() async -> String? {
        if let cached = ITorahPairingClient.cachedDeviceKey() {
            return cached
        }
        #if !SWIFT_PACKAGE
        return await MainActor.run {
            ServerManager.shared.servers.first {
                ITorahPairingClient.manages($0.address) &&
                $0.key.range(of: "^[a-f0-9]{64}$", options: .regularExpression) != nil
            }?.key
        }
        #else
        return nil
        #endif
    }

    public static func reportOutcome(_ row: BridgeRequest) async {
        await shared.reportOutcome(row)
    }

    public func reportOutcome(_ row: BridgeRequest) async {
        guard let deviceKey = await Self.resolveDeviceKey() else {
            await iTorahBridge.shared.recordDiagnostic("Relay skipped upload: device not paired")
            return
        }
        var ledger = loadLedger()
        let serverRequestID = ledger.bridgeToServer[row.id] ?? ledger.latestPendingServerRequestID ?? row.id
        let attached = (try? await iTorahBridge.shared.files(id: row.id, result: true)) ?? []
        let encodedFiles = Self.encodeFiles(attached)

        let body = BridgeResultPayload(
            device_key: deviceKey,
            request_id: serverRequestID,
            bridge_request_id: row.id,
            status: row.status,
            error: row.error,
            text: row.result?.text,
            json: row.result?.json,
            urls: (row.result?.urls ?? []).map(\.absoluteString),
            shortcut_name: row.shortcutRoute?.name,
            files: encodedFiles
        )
        do {
            try await postResult(body)
            if ledger.latestPendingServerRequestID == serverRequestID {
                ledger.latestPendingServerRequestID = nil
                saveLedger(ledger)
            }
            await iTorahBridge.shared.recordDiagnostic("Relay uploaded \(serverRequestID) status=\(row.status) files=\(encodedFiles.count)")
        } catch {
            await iTorahBridge.shared.recordDiagnostic("Relay upload failed \(serverRequestID): \(error.localizedDescription)")
        }
    }

    public func submitDirectResult(
        requestID: String?,
        shortcutName: String?,
        text: String?,
        json: String?,
        files: [IntentFile]
    ) async throws -> Int {
        guard let deviceKey = await Self.resolveDeviceKey() else {
            throw BridgeFailure.invalidInput
        }
        await drainInbox()
        var ledger = loadLedger()
        let resolvedID = requestID
            .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
            .flatMap { $0.isEmpty ? nil : $0 }
            ?? ledger.latestPendingServerRequestID
            ?? "manual-sync-\(Int(Date().timeIntervalSince1970))"

        let encodedFiles = Self.encodeFiles(files)
        let body = BridgeResultPayload(
            device_key: deviceKey,
            request_id: resolvedID,
            bridge_request_id: nil,
            status: "completed",
            error: nil,
            text: text,
            json: json,
            urls: [],
            shortcut_name: shortcutName,
            files: encodedFiles
        )
        try await postResult(body)
        if ledger.latestPendingServerRequestID == resolvedID {
            ledger.latestPendingServerRequestID = nil
            saveLedger(ledger)
        }
        await iTorahBridge.shared.recordDiagnostic("Direct upload \(resolvedID) files=\(encodedFiles.count)")
        return encodedFiles.count
    }

    public func requestMCPCode() async throws -> MCPCodeResponse {
        guard let deviceKey = await Self.resolveDeviceKey(),
              let url = URL(string: Self.endpoint + "/bridge/mcp-code") else {
            throw BridgeFailure.invalidInput
        }
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.timeoutInterval = 15
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try JSONSerialization.data(withJSONObject: ["device_key": deviceKey])
        let (data, response) = try await URLSession.shared.data(for: request)
        guard let http = response as? HTTPURLResponse, http.statusCode == 200,
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let payload = obj["data"] as? [String: Any],
              let code = payload["mcp_code"] as? String else {
            throw BridgeFailure.notification("Server rejected MCP code request")
        }
        return MCPCodeResponse(
            code: code,
            expiresIn: (payload["expires_in"] as? Int) ?? 900,
            mcpURL: (payload["mcp_url"] as? String) ?? (Self.endpoint + "/mcp")
        )
    }

    private func postResult(_ payload: BridgeResultPayload) async throws {
        guard let url = URL(string: Self.endpoint + "/bridge/result") else {
            throw BridgeFailure.invalidInput
        }
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.timeoutInterval = 30
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try JSONEncoder().encode(payload)
        let (_, response) = try await URLSession.shared.data(for: request)
        guard let http = response as? HTTPURLResponse, (200..<300).contains(http.statusCode) else {
            let status = (response as? HTTPURLResponse)?.statusCode ?? 0
            throw BridgeFailure.notification("HTTP \(status) uploading bridge result")
        }
    }

    private static func encodeFiles(_ files: [IntentFile]) -> [UploadedFilePayload] {
        var result: [UploadedFilePayload] = []
        var totalBytes = 0
        for file in files {
            let data = file.data
            if data.isEmpty || totalBytes + data.count > maxTotalUploadBytes { continue }
            totalBytes += data.count
            result.append(
                UploadedFilePayload(
                    filename: file.filename,
                    uti: file.type?.identifier,
                    data_b64: data.base64EncodedString()
                )
            )
        }
        return result
    }
}

/// Optional direct Shortcut action for uploading Get My Shortcuts output (files/JSON/text)
/// straight to the Oracle MCP cache, matching either the latest pending server request or manual sync.
public struct UploadShortcutsSnapshotIntent: AppIntent {
    public static let title: LocalizedStringResource = "Upload Shortcuts to iTorah Hub"
    public static let description = IntentDescription("Uploads Shortcut files, JSON, or text directly to your paired iTorah Oracle server for ChatGPT MCP inspection.")
    public static let supportedModes: IntentModes = [.background]

    @Parameter(title: "Shortcut Files")
    public var files: [IntentFile]?

    @Parameter(title: "JSON")
    public var json: String?

    @Parameter(title: "Text")
    public var text: String?

    @Parameter(title: "Shortcut Name")
    public var shortcutName: String?

    @Parameter(title: "Server Request ID (optional)")
    public var requestID: String?

    public init() {}

    public func perform() async throws -> some IntentResult & ReturnsValue<String> {
        let count = try await ITorahBridgeRelay.shared.submitDirectResult(
            requestID: requestID,
            shortcutName: shortcutName,
            text: text,
            json: json,
            files: files ?? []
        )
        return .result(value: "Uploaded \(count) file(s) to iTorah Hub")
    }
}
