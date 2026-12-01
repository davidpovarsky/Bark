// Materialized into Common/ServerManager.swift by apply_pairing_overlay.py.
import Security

enum ITorahPairingClient {
    static let endpoint = "https://torah-social.tail0a6c7d.ts.net:10000/itorah-push"
    static let updateNotification = Notification.Name("iTorahPairingUpdate")
    // Accessed from the main queue only.
    private(set) static var pendingCode: String?
    private(set) static var statusMessage: String?

    static func manages(_ address: String) -> Bool {
        address.trimmingCharacters(in: CharacterSet(charactersIn: "/")) == endpoint
    }

    private static func installationSecret() -> String? {
        let identity: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: "com.itorah.shortcuts.hub.pairing",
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

    private static func persistDeviceKey(_ key: String) {
        let identity: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: "com.itorah.shortcuts.hub.pairing",
            kSecAttrAccount as String: "device-key-v1"
        ]
        var update = identity
        update[kSecValueData as String] = Data(key.utf8)
        let status = SecItemUpdate(identity as CFDictionary, [kSecValueData as String: Data(key.utf8)] as CFDictionary)
        if status == errSecItemNotFound {
            var add = identity
            add[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
            add[kSecValueData as String] = Data(key.utf8)
            _ = SecItemAdd(add as CFDictionary, nil)
        }
    }

    static func cachedDeviceKey() -> String? {
        var query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: "com.itorah.shortcuts.hub.pairing",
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

    static func register(_ server: Server, token: String) -> Observable<(Server, String?)> {
        return Observable.create { observer in
            guard manages(server.address), let secret = installationSecret(),
                  let url = URL(string: endpoint + "/register") else {
                DispatchQueue.main.async {
                    statusMessage = "Unable to initialize secure iTorah pairing."
                    NotificationCenter.default.post(name: updateNotification, object: nil)
                    observer.onNext((server, nil))
                    observer.onCompleted()
                }
                return Disposables.create()
            }
            var request = URLRequest(url: url)
            request.httpMethod = "POST"
            request.timeoutInterval = 15
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            request.httpBody = try? JSONSerialization.data(withJSONObject: [
                "installation_secret": secret, "devicetoken": token
            ])
            let task = URLSession.shared.dataTask(with: request) { body, response, _ in
                let status = (response as? HTTPURLResponse)?.statusCode ?? 0
                let envelope = body.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }
                let data = envelope?["data"] as? [String: Any]
                DispatchQueue.main.async {
                    var key: String?
                    pendingCode = nil
                    statusMessage = nil
                    if status == 200, let returned = data?["key"] as? String,
                       returned.range(of: "^[a-f0-9]{64}$", options: .regularExpression) != nil {
                        key = returned
                        persistDeviceKey(returned)
                    } else if status == 202, let code = data?["pairing_code"] as? String,
                              code.range(of: "^[0-9]{8}$", options: .regularExpression) != nil {
                        pendingCode = code
                    } else {
                        statusMessage = "iTorah server registration failed. Tap Test to retry."
                    }
                    observer.onNext((server, key))
                    observer.onCompleted()
                    NotificationCenter.default.post(name: updateNotification, object: nil)
                }
            }
            task.resume()
            return Disposables.create { task.cancel() }
        }
    }
}
