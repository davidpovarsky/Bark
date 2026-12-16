// Materialized into Common/ServerManager.swift by apply_pairing_overlay.py.
import Security
import CryptoKit
import DeviceCheck
import Foundation

public enum ITorahPairingClient {
    public static var endpoint: String {
        if let configured = Bundle.main.infoDictionary?["iTorahPushEndpoint"] as? String {
            let trimmed = configured.trimmingCharacters(in: CharacterSet(charactersIn: "/ "))
            if !trimmed.isEmpty { return trimmed }
        }
        return "https://torah-social.tail0a6c7d.ts.net:10000/itorah-push"
    }
    public static var bundleIdentifier: String {
        if let configured = Bundle.main.infoDictionary?["iTorahPushBundleID"] as? String {
            let trimmed = configured.trimmingCharacters(in: .whitespacesAndNewlines)
            if !trimmed.isEmpty { return trimmed }
        }
        return "com.itorah.shortcuts.hub"
    }
    public static let updateNotification = Notification.Name("iTorahPairingUpdate")
    // Accessed from the main queue only.
    public private(set) static var statusMessage: String?

    public static func manages(_ address: String) -> Bool {
        address.trimmingCharacters(in: CharacterSet(charactersIn: "/")) == endpoint
    }

    private static func installationSecret() -> String? {
        let identity: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: "installation-v1"
        ]
        func read() -> String? {
            var query = identity
            query[kSecReturnData as String] = true
            query[kSecMatchLimit as String] = kSecMatchLimitOne
            var item: CFTypeRef?
            guard SecItemCopyMatching(query as CFDictionary, &item) == errSecSuccess,
                  let bytes = item as? Data,
                  let value = String(data: bytes, encoding: .utf8), value.count == 64 else {
                return nil
            }
            return value
        }
        if let existing = read() { return existing }
        var bytes = [UInt8](repeating: 0, count: 32)
        let status = bytes.withUnsafeMutableBytes { buffer -> OSStatus in
            guard let pointer = buffer.baseAddress else { return errSecParam }
            return SecRandomCopyBytes(kSecRandomDefault, buffer.count, pointer)
        }
        guard status == errSecSuccess else { return nil }
        let value = bytes.map { String(format: "%02x", $0) }.joined()
        var add = identity
        add[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        add[kSecValueData as String] = Data(value.utf8)
        let result = SecItemAdd(add as CFDictionary, nil)
        if result == errSecSuccess { return value }
        if result == errSecDuplicateItem { return read() }
        return nil
    }

    public static func cachedDeviceKey() -> String? {
        var query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: "device-key-v1",
            kSecReturnData as String: true,
            kSecMatchLimit as String: kSecMatchLimitOne
        ]
        var item: CFTypeRef?
        guard SecItemCopyMatching(query as CFDictionary, &item) == errSecSuccess,
              let bytes = item as? Data,
              let value = String(data: bytes, encoding: .utf8),
              value.range(of: "^[a-f0-9]{64}$", options: .regularExpression) != nil else {
            return nil
        }
        return value
    }

    private static var service: String {
        if let configured = Bundle.main.infoDictionary?["iTorahPairingKeychainService"] as? String {
            let trimmed = configured.trimmingCharacters(in: .whitespacesAndNewlines)
            if !trimmed.isEmpty { return trimmed }
        }
        return "com.itorah.shortcuts.hub.pairing"
    }

    private static func readKeychain(_ account: String) -> String? {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
            kSecReturnData as String: true,
            kSecMatchLimit as String: kSecMatchLimitOne
        ]
        var item: CFTypeRef?
        guard SecItemCopyMatching(query as CFDictionary, &item) == errSecSuccess,
              let data = item as? Data else { return nil }
        return String(data: data, encoding: .utf8)
    }

    private static func writeKeychain(_ value: String, account: String) throws {
        let identity: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account
        ]
        let data = Data(value.utf8)
        var result = SecItemUpdate(identity as CFDictionary,
                                   [kSecValueData as String: data] as CFDictionary)
        if result == errSecItemNotFound {
            var add = identity
            add[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
            add[kSecValueData as String] = data
            result = SecItemAdd(add as CFDictionary, nil)
        }
        guard result == errSecSuccess else { throw RegistrationError.keychain }
    }

    private static func deleteKeychain(_ account: String) throws {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account
        ]
        let result = SecItemDelete(query as CFDictionary)
        guard result == errSecSuccess || result == errSecItemNotFound else {
            throw RegistrationError.keychain
        }
    }

    public enum RegistrationError: Error {
        case unsupported, keychain, invalidResponse, server(Int)
    }

    @MainActor private static var active: Task<String, Error>?
    @MainActor private static var activeToken: String?

    // Keep the network task independent of Rx subscriptions. A repeated
    // foreground/APNs callback must not create a second App Attest key.
    @MainActor public static func registeredKey(token: String) async throws -> String {
        if let active {
            if activeToken == token { return try await active.value }
            _ = try? await active.value
            return try await registeredKey(token: token)
        }
        let work = Task { @MainActor in
            defer {
                active = nil
                activeToken = nil
            }
            // A temporary network/Apple/backend failure must not require a
            // manual refresh. The task is shared by concurrent APNs callbacks.
            for attempt in 0..<3 {
                do {
                    return try await enroll(token: token)
                } catch RegistrationError.unsupported {
                    throw RegistrationError.unsupported
                } catch RegistrationError.keychain {
                    throw RegistrationError.keychain
                } catch {
                    if attempt == 2 { throw error }
                    if case RegistrationError.server(let status) = error,
                       status != 429 && status < 500 {
                        throw error
                    }
                    try await Task.sleep(nanoseconds: UInt64(2 << attempt) * 1_000_000_000)
                }
            }
            throw RegistrationError.invalidResponse
        }
        active = work
        activeToken = token
        return try await work.value
    }

    private struct Response: Decodable {
        let code: Int
        let data: Payload?
    }
    private struct Payload: Decodable {
        let challenge: String?
        let mode: String?
        let key: String?
        let state: String?
        let pairing_code: String?
        let expires_in: Int?
    }

    public enum PairingCodeResult: Sendable, Equatable {
        case paired(deviceKey: String)
        case pending(code: String, expiresIn: Int)
    }

    /// Manual pairing-code registration against /register (works on development builds or when App Attest is not enabled for a bundle).
    public static func registerWithPairingCode(token: String) async throws -> PairingCodeResult {
        guard let secret = installationSecret() else { throw RegistrationError.keychain }
        let normalizedToken = token.lowercased()
        var fields = ["installation_secret": secret, "devicetoken": normalizedToken]
        if bundleIdentifier != "com.itorah.shortcuts.hub" {
            fields["bundle_id"] = bundleIdentifier
        }
        guard let url = URL(string: endpoint + "/register") else { throw RegistrationError.invalidResponse }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.timeoutInterval = 30
        req.cachePolicy = .reloadIgnoringLocalCacheData
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = try JSONEncoder().encode(fields)
        let (data, response) = try await URLSession.shared.data(for: req)
        guard let http = response as? HTTPURLResponse else { throw RegistrationError.invalidResponse }
        guard http.statusCode == 200 || http.statusCode == 202 else { throw RegistrationError.server(http.statusCode) }
        let decoded = try JSONDecoder().decode(Response.self, from: data)
        guard let payload = decoded.data else { throw RegistrationError.invalidResponse }
        if http.statusCode == 200, let key = payload.key,
           key.range(of: "^[a-f0-9]{64}$", options: .regularExpression) != nil {
            try writeKeychain(key, account: "device-key-v1")
            return .paired(deviceKey: key)
        }
        if let code = payload.pairing_code {
            return .pending(code: code, expiresIn: payload.expires_in ?? 900)
        }
        throw RegistrationError.invalidResponse
    }

    private static func request(_ path: String, _ fields: [String: String]) async throws -> Payload {
        guard let url = URL(string: endpoint + path) else { throw RegistrationError.invalidResponse }
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.timeoutInterval = 30
        request.cachePolicy = .reloadIgnoringLocalCacheData
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try JSONEncoder().encode(fields)
        let (data, response) = try await URLSession.shared.data(for: request)
        guard let http = response as? HTTPURLResponse else { throw RegistrationError.invalidResponse }
        guard http.statusCode == 200 else { throw RegistrationError.server(http.statusCode) }
        let decoded = try JSONDecoder().decode(Response.self, from: data)
        guard decoded.code == 200, let payload = decoded.data else { throw RegistrationError.invalidResponse }
        return payload
    }

    private struct PendingEvidence: Codable {
        let keyID: String
        let tokenDigest: String
        let challenge: String
        let proof: String
    }

    private static let keyAccount = "app-attest-key-id-v2"
    private static let pendingAccount = "app-attest-pending-v2"

    private static func accept(_ payload: Payload) throws -> String {
        guard let key = payload.key,
              key.range(of: "^[a-f0-9]{64}$", options: .regularExpression) != nil else {
            throw RegistrationError.invalidResponse
        }
        try writeKeychain(key, account: "device-key-v1")
        try deleteKeychain(pendingAccount)
        return key
    }

    @MainActor private static func enroll(token: String, mayRotate: Bool = true) async throws -> String {
        let attest = DCAppAttestService.shared
        guard attest.isSupported else { throw RegistrationError.unsupported }
        guard let secret = installationSecret() else { throw RegistrationError.keychain }
        let normalizedToken = token.lowercased()
        let tokenDigest = Data(SHA256.hash(data: Data(normalizedToken.utf8))).base64EncodedString()
        let kid: String
        if let stored = readKeychain(keyAccount) {
            kid = stored
        } else {
            kid = try await attest.generateKey()
            try writeKeychain(kid, account: keyAccount)
        }
        var fields = ["installation_secret": secret, "devicetoken": normalizedToken, "key_id": kid]
        if bundleIdentifier != "com.itorah.shortcuts.hub" {
            fields["bundle_id"] = bundleIdentifier
        }
        // A lost HTTP response must not cause a second attestation of the same
        // hardware key. Retry the original one-time evidence before asking
        // for a new challenge; if it was already consumed, use an assertion.
        if let pending = readKeychain(pendingAccount),
           let saved = try? JSONDecoder().decode(PendingEvidence.self, from: Data(pending.utf8)),
           saved.keyID == kid, saved.tokenDigest == tokenDigest {
            var retry = fields
            retry["challenge"] = saved.challenge
            retry["proof"] = saved.proof
            do {
                return try accept(await request("/register/attest", retry))
            } catch RegistrationError.server(let status) {
                if status == 403 || status == 429 || status == 503 {
                    try deleteKeychain(pendingAccount)
                    // A 503 may indicate a verified but not yet mapped device;
                    // its next request will use a signed assertion.
                    if status == 429 { throw RegistrationError.server(status) }
                } else {
                    throw RegistrationError.server(status)
                }
            }
        } else {
            try deleteKeychain(pendingAccount)
        }
        var challengeFields = fields
        if let recovery = cachedDeviceKey() {
            challengeFields["recovery_key"] = recovery
        }
        let response = try await request("/register/challenge", challengeFields)
        guard let challenge = response.challenge,
              challenge.range(of: "^[a-f0-9]{64}$", options: .regularExpression) != nil,
              let mode = response.mode, ["attest", "assert", "rotate"].contains(mode) else {
            throw RegistrationError.invalidResponse
        }
        let clientData = Data(["itorah-registration-v2", mode, challenge, secret,
                               normalizedToken, kid].joined(separator: "\n").utf8)
        let hash = Data(SHA256.hash(data: clientData))
        let proof: Data
        do {
            if mode == "assert" {
                proof = try await attest.generateAssertion(kid, clientDataHash: hash)
            } else {
                proof = try await attest.attestKey(kid, clientDataHash: hash)
            }
        } catch {
            // A key in the device-only Keychain can survive an app reinstall,
            // while its App Attest private key does not. Replace only on the
            // explicit DeviceCheck invalid-key error; the server independently
            // verifies the original installation credential and fresh proof.
            if mayRotate, let dcError = error as? DCError, dcError.code == .invalidKey {
                try deleteKeychain(keyAccount)
                try deleteKeychain(pendingAccount)
                try await Task.sleep(nanoseconds: 2_100_000_000)
                return try await enroll(token: normalizedToken, mayRotate: false)
            }
            throw error
        }
        fields["challenge"] = challenge
        fields["proof"] = proof.base64EncodedString()
        let pending = PendingEvidence(keyID: kid, tokenDigest: tokenDigest,
                                      challenge: challenge, proof: proof.base64EncodedString())
        try writeKeychain(String(decoding: try JSONEncoder().encode(pending), as: UTF8.self),
                          account: pendingAccount)
        do {
            return try accept(await request("/register/attest", fields))
        } catch RegistrationError.server(let status) {
            // The server returns an explicit status only after receiving the
            // evidence. Never persist an already rejected proof indefinitely.
            try deleteKeychain(pendingAccount)
            throw RegistrationError.server(status)
        }
    }

#if !SWIFT_PACKAGE
    static func register(_ server: Server, token: String) -> Observable<(Server, String?)> {
        Observable.create { observer in
            let task = Task { @MainActor in
                let hebrew = Locale.preferredLanguages.first?.hasPrefix("he") == true
                var key: String?
                do {
                    key = try await registeredKey(token: token)
                    statusMessage = nil
                } catch RegistrationError.unsupported {
                    statusMessage = hebrew ? "אימות מאובטח אינו זמין במכשיר זה." : "Secure registration is unavailable on this device."
                } catch {
                    statusMessage = hebrew ? "לא ניתן להתחבר כרגע. נסה שוב." : "Unable to connect. Please retry."
                }
                guard !Task.isCancelled else { return }
                observer.onNext((server, key))
                observer.onCompleted()
                NotificationCenter.default.post(name: updateNotification, object: nil)
            }
            return Disposables.create { task.cancel() }
        }
    }
#endif
}
