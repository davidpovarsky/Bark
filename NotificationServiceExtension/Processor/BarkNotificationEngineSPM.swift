#if SWIFT_PACKAGE
import AVFAudio
import CommonCrypto
import CryptoKit
import Foundation
import Intents
import UniformTypeIdentifiers
@_exported import UIKit
@_exported import UserNotifications

public protocol NotificationContentProcessor {
    func process(identifier: String, content bestAttemptContent: UNMutableNotificationContent) async throws -> UNMutableNotificationContent
}

public enum NotificationContentProcessorError: Error {
    case error(content: UNMutableNotificationContent)
}

extension UNNotificationContent {
    var bodyText: String {
        guard let aps = self.userInfo["aps"] as? [String: Any],
              let alert = aps["alert"] as? [String: Any],
              let bodyText = alert["body"] as? String
        else {
            return self.body
        }
        return bodyText
    }
}

/// Shared App Group configuration & helpers for BarkNotificationProcessors.
public enum BarkSharedGroup {
    public static func appGroupID(fallback: String = "group.com.itorah.shared") -> String {
        if let configured = Bundle.main.infoDictionary?["iTorahShortcutsAppGroup"] as? String,
           !configured.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            return configured
        }
        return fallback
    }

    public static func containerURL(fallback: String = "group.com.itorah.shared") -> URL? {
        FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: appGroupID(fallback: fallback))
    }

    public static func userDefaults(fallback: String = "group.com.itorah.shared") -> UserDefaults? {
        UserDefaults(suiteName: appGroupID(fallback: fallback))
    }
}

/// Per-group 1-hour mute storage shared between the main app, NSE, and Notification Actions.
public enum BarkGroupMuteStore {
    private static let key = "itorah.bark.groupMuteMap.v1"

    public static func mute(group: String, duration: TimeInterval = 3600, appGroupFallback: String = "group.com.itorah.shared") {
        guard let defaults = BarkSharedGroup.userDefaults(fallback: appGroupFallback) else { return }
        var map = (defaults.dictionary(forKey: key) as? [String: TimeInterval]) ?? [:]
        map[group] = Date().addingTimeInterval(duration).timeIntervalSince1970
        defaults.set(map, forKey: key)
    }

    public static func isMuted(group: String, appGroupFallback: String = "group.com.itorah.shared") -> Bool {
        guard let defaults = BarkSharedGroup.userDefaults(fallback: appGroupFallback),
              let map = defaults.dictionary(forKey: key) as? [String: TimeInterval],
              let until = map[group] else {
            return false
        }
        return Date(timeIntervalSince1970: until) > Date()
    }
}

/// Optional E2E push encryption key configuration stored in shared App Group (compatible with Bark AES-CBC / AES-GCM).
public struct BarkPushCryptoConfig: Codable, Sendable {
    public let algorithm: String // "AES128", "AES192", "AES256"
    public let mode: String      // "CBC", "ECB", "GCM"
    public let key: String
    public let iv: String?

    public init(algorithm: String = "AES256", mode: String = "GCM", key: String, iv: String? = nil) {
        self.algorithm = algorithm
        self.mode = mode
        self.key = key
        self.iv = iv
    }

    private static let storageKey = "itorah.bark.cryptoConfig.v1"

    public static func load(appGroupFallback: String = "group.com.itorah.shared") -> BarkPushCryptoConfig? {
        guard let defaults = BarkSharedGroup.userDefaults(fallback: appGroupFallback),
              let data = defaults.data(forKey: storageKey) else {
            return nil
        }
        return try? JSONDecoder().decode(BarkPushCryptoConfig.self, from: data)
    }

    public static func save(_ config: BarkPushCryptoConfig?, appGroupFallback: String = "group.com.itorah.shared") {
        guard let defaults = BarkSharedGroup.userDefaults(fallback: appGroupFallback) else { return }
        if let config, let data = try? JSONEncoder().encode(config) {
            defaults.set(data, forKey: storageKey)
        } else {
            defaults.removeObject(forKey: storageKey)
        }
    }
}

/// Native URLSession image downloader & disk cache in the shared App Group (replaces Kingfisher with zero external deps).
public enum BarkImageCache {
    public static func downloadAndCache(urlString: String, appGroupFallback: String = "group.com.itorah.shared") async -> (fileURL: URL, data: Data, uti: String)? {
        let trimmed = urlString.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let remoteURL = URL(string: trimmed),
              let scheme = remoteURL.scheme?.lowercased(),
              scheme == "https" || scheme == "http" else {
            return nil
        }

        let cacheDir: URL
        if let groupURL = BarkSharedGroup.containerURL(fallback: appGroupFallback) {
            cacheDir = groupURL.appendingPathComponent("BarkImageCache", isDirectory: true)
        } else {
            cacheDir = FileManager.default.temporaryDirectory.appendingPathComponent("BarkImageCache", isDirectory: true)
        }
        try? FileManager.default.createDirectory(at: cacheDir, withIntermediateDirectories: true)

        let digest = SHA256.hash(data: Data(trimmed.utf8)).map { String(format: "%02x", $0) }.joined()

        // Check existing cached file (any supported extension)
        for ext in ["png", "jpg", "gif", "heic", "webp"] {
            let candidate = cacheDir.appendingPathComponent("\(digest).\(ext)")
            if let data = try? Data(contentsOf: candidate), !data.isEmpty {
                return (candidate, data, utiFor(data: data, pathExtension: ext))
            }
        }

        // Download with 10s timeout (fitting comfortably inside iOS NSE 30s budget)
        var req = URLRequest(url: remoteURL)
        req.timeoutInterval = 10
        req.cachePolicy = .returnCacheDataElseLoad
        guard let (data, response) = try? await URLSession.shared.data(for: req),
              let http = response as? HTTPURLResponse,
              (200..<300).contains(http.statusCode),
              !data.isEmpty,
              data.count <= 15 * 1024 * 1024 else {
            return nil
        }

        let (ext, uti) = detectFormat(data: data, mimeType: http.mimeType, urlPathExtension: remoteURL.pathExtension)
        let dest = cacheDir.appendingPathComponent("\(digest).\(ext)")
        try? data.write(to: dest, options: .atomic)
        return (dest, data, uti)
    }

    private static func detectFormat(data: Data, mimeType: String?, urlPathExtension: String) -> (String, String) {
        let bytes = [UInt8](data.prefix(12))
        if bytes.count >= 4 && bytes[0] == 0x89 && bytes[1] == 0x50 && bytes[2] == 0x4E && bytes[3] == 0x47 {
            return ("png", UTType.png.identifier)
        }
        if bytes.count >= 3 && bytes[0] == 0xFF && bytes[1] == 0xD8 && bytes[2] == 0xFF {
            return ("jpg", UTType.jpeg.identifier)
        }
        if bytes.count >= 4 && bytes[0] == 0x47 && bytes[1] == 0x49 && bytes[2] == 0x46 && bytes[3] == 0x38 {
            return ("gif", UTType.gif.identifier)
        }
        if bytes.count >= 12,
           let ftyp = String(bytes: bytes[4..<8], encoding: .ascii), ftyp == "ftyp" {
            return ("heic", UTType.heic.identifier)
        }
        let mime = (mimeType ?? "").lowercased()
        if mime.contains("jpeg") || mime.contains("jpg") { return ("jpg", UTType.jpeg.identifier) }
        if mime.contains("gif") { return ("gif", UTType.gif.identifier) }
        if mime.contains("heic") { return ("heic", UTType.heic.identifier) }
        let ext = urlPathExtension.lowercased()
        if ext == "jpg" || ext == "jpeg" { return ("jpg", UTType.jpeg.identifier) }
        if ext == "gif" { return ("gif", UTType.gif.identifier) }
        return ("png", UTType.png.identifier)
    }

    private static func utiFor(data: Data, pathExtension: String) -> String {
        detectFormat(data: data, mimeType: nil, urlPathExtension: pathExtension).1
    }
}

// MARK: - 1. Ciphertext Processor (E2E Encrypted Bark Push)

final class SPMCiphertextProcessor: NotificationContentProcessor {
    let appGroupFallback: String
    init(appGroupFallback: String) { self.appGroupFallback = appGroupFallback }

    func process(identifier: String, content bestAttemptContent: UNMutableNotificationContent) async throws -> UNMutableNotificationContent {
        guard let ciphertext = bestAttemptContent.userInfo["ciphertext"] as? String,
              !ciphertext.isEmpty,
              let config = BarkPushCryptoConfig.load(appGroupFallback: appGroupFallback) else {
            return bestAttemptContent
        }

        let ivString = (bestAttemptContent.userInfo["iv"] as? String) ?? config.iv
        guard let plaintext = decrypt(ciphertextBase64: ciphertext, config: config, ivString: ivString),
              let jsonData = plaintext.data(using: .utf8),
              let rawMap = try? JSONSerialization.jsonObject(with: jsonData) as? [String: Any] else {
            return bestAttemptContent
        }

        var normalized: [AnyHashable: Any] = bestAttemptContent.userInfo
        var alert = (normalized["aps"] as? [String: Any])?["alert"] as? [String: Any] ?? [:]

        for (k, v) in rawMap {
            let lk = k.lowercased()
            if let num = v as? NSNumber, !(v is Bool) {
                normalized[lk] = num.stringValue
            } else {
                normalized[lk] = v
            }
        }

        if let title = normalized["title"] as? String {
            bestAttemptContent.title = title
            alert["title"] = title
        }
        if let subtitle = normalized["subtitle"] as? String {
            bestAttemptContent.subtitle = subtitle
            alert["subtitle"] = subtitle
        }
        if let body = normalized["body"] as? String {
            bestAttemptContent.body = body
            alert["body"] = body
        }
        if let group = normalized["group"] as? String, !group.isEmpty {
            bestAttemptContent.threadIdentifier = group
        }
        if var sound = normalized["sound"] as? String, !sound.isEmpty {
            if !sound.hasSuffix(".caf") { sound += ".caf" }
            bestAttemptContent.sound = UNNotificationSound(named: UNNotificationSoundName(rawValue: sound))
            var aps = normalized["aps"] as? [String: Any] ?? [:]
            aps["sound"] = sound
            normalized["aps"] = aps
        }
        if let badgeStr = normalized["badge"] as? String, let badgeVal = Int(badgeStr) {
            bestAttemptContent.badge = NSNumber(value: badgeVal)
        }
        var aps = normalized["aps"] as? [String: Any] ?? [:]
        aps["alert"] = alert
        normalized["aps"] = aps
        bestAttemptContent.userInfo = normalized
        return bestAttemptContent
    }

    private func decrypt(ciphertextBase64: String, config: BarkPushCryptoConfig, ivString: String?) -> String? {
        guard let cipherData = Data(base64Encoded: ciphertextBase64),
              let keyData = config.key.data(using: .utf8) else {
            return nil
        }
        let mode = config.mode.uppercased()
        if mode == "GCM" {
            guard let ivData = ivString?.data(using: .utf8),
                  cipherData.count > 16 else {
                return nil
            }
            let tagStart = cipherData.count - 16
            let ct = cipherData.prefix(tagStart)
            let tag = cipherData.suffix(16)
            guard let nonce = try? AES.GCM.Nonce(data: ivData),
                  let box = try? AES.GCM.SealedBox(nonce: nonce, ciphertext: ct, tag: tag),
                  let plain = try? AES.GCM.open(box, using: SymmetricKey(data: keyData)) else {
                return nil
            }
            return String(data: plain, encoding: .utf8)
        }

        // AES-CBC or AES-ECB via CommonCrypto
        let ivData = ivString?.data(using: .utf8)
        let options: CCOptions = (mode == "ECB") ? CCOptions(kCCOptionPKCS7Padding | kCCOptionECBMode) : CCOptions(kCCOptionPKCS7Padding)
        var outLength = 0
        var outBytes = [UInt8](repeating: 0, count: cipherData.count + kCCBlockSizeAES128)
        let status = keyData.withUnsafeBytes { keyPtr in
            cipherData.withUnsafeBytes { dataPtr in
                let perform: (UnsafeRawPointer?) -> CCCryptorStatus = { ivPtr in
                    CCCrypt(
                        CCOperation(kCCDecrypt),
                        CCAlgorithm(kCCAlgorithmAES),
                        options,
                        keyPtr.baseAddress, keyData.count,
                        ivPtr,
                        dataPtr.baseAddress, cipherData.count,
                        &outBytes, outBytes.count,
                        &outLength
                    )
                }
                if let ivData, mode != "ECB" {
                    return ivData.withUnsafeBytes { perform($0.baseAddress) }
                }
                return perform(nil)
            }
        }
        guard status == kCCSuccess else { return nil }
        return String(bytes: outBytes.prefix(outLength), encoding: .utf8)
    }
}

// MARK: - 2. Markdown Processor (Rich Markdown -> Clean Readable Body)

final class SPMMarkdownProcessor: NotificationContentProcessor {
    func process(identifier: String, content bestAttemptContent: UNMutableNotificationContent) async throws -> UNMutableNotificationContent {
        guard let markdown = bestAttemptContent.userInfo["markdown"] as? String,
              !markdown.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            return bestAttemptContent
        }
        let rendered: String
        if let attr = try? AttributedString(markdown: markdown, options: .init(interpretedSyntax: .inlineOnlyPreservingWhitespace)) {
            rendered = String(attr.characters)
        } else {
            rendered = markdown
        }
        let cleaned = rendered.replacingOccurrences(of: "\n\n+", with: "\n", options: .regularExpression)
        bestAttemptContent.body = cleaned
        var aps = bestAttemptContent.userInfo["aps"] as? [String: Any] ?? [:]
        var alert = aps["alert"] as? [String: Any] ?? [:]
        alert["body"] = cleaned
        aps["alert"] = alert
        bestAttemptContent.userInfo["aps"] = aps
        return bestAttemptContent
    }
}

// MARK: - 3. Mute Group Processor

final class SPMMuteProcessor: NotificationContentProcessor {
    let appGroupFallback: String
    init(appGroupFallback: String) { self.appGroupFallback = appGroupFallback }

    func process(identifier: String, content bestAttemptContent: UNMutableNotificationContent) async throws -> UNMutableNotificationContent {
        let groupName = bestAttemptContent.threadIdentifier
        if BarkGroupMuteStore.isMuted(group: groupName, appGroupFallback: appGroupFallback) {
            bestAttemptContent.interruptionLevel = .passive
        }
        return bestAttemptContent
    }
}

// MARK: - 4. Call Processor (30-Second Continuous Ringtone via AVAudioFile)

final class SPMCallProcessor: NotificationContentProcessor {
    let appGroupFallback: String
    init(appGroupFallback: String) { self.appGroupFallback = appGroupFallback }

    func process(identifier: String, content bestAttemptContent: UNMutableNotificationContent) async throws -> UNMutableNotificationContent {
        let rawCall = bestAttemptContent.userInfo["call"]
        let isCall = (rawCall as? String == "1") || (rawCall as? Int == 1) || (rawCall as? Bool == true)
        guard isCall else { return bestAttemptContent }

        let apsSound = (bestAttemptContent.userInfo["aps"] as? [String: Any])?["sound"] as? String
        let parts = apsSound?.split(separator: ".")
        let soundName: String
        let soundType: String
        if let parts, parts.count == 2, parts[1].lowercased() == "caf" {
            soundName = String(parts[0])
            soundType = "caf"
        } else {
            soundName = "multiwayinvitation"
            soundType = "caf"
        }

        if let longURL = buildOrFetchLongSound(soundName: soundName, soundType: soundType) {
            bestAttemptContent.sound = UNNotificationSound(named: UNNotificationSoundName(rawValue: longURL.lastPathComponent))
        }
        return bestAttemptContent
    }

    private func buildOrFetchLongSound(soundName: String, soundType: String) -> URL? {
        guard let soundsDir = BarkSharedGroup.containerURL(fallback: appGroupFallback)?.appendingPathComponent("Library/Sounds", isDirectory: true) else {
            return nil
        }
        try? FileManager.default.createDirectory(at: soundsDir, withIntermediateDirectories: true)

        let longName = "bark.call.\(soundName).\(soundType)"
        let dest = soundsDir.appendingPathComponent(longName)
        if FileManager.default.fileExists(atPath: dest.path) {
            return dest
        }

        // Look in shared Library/Sounds, then main bundle, then SPM module resource bundle
        let candidates: [URL?] = [
            soundsDir.appendingPathComponent("\(soundName).\(soundType)"),
            Bundle.main.url(forResource: soundName, withExtension: soundType),
            Bundle.module.url(forResource: soundName, withExtension: soundType, subdirectory: "BarkSoundsResources"),
            Bundle.module.url(forResource: soundName, withExtension: soundType),
        ]
        guard let inputURL = candidates.compactMap({ $0 }).first(where: { FileManager.default.fileExists(atPath: $0.path) }) else {
            return nil
        }

        do {
            let inputFile = try AVAudioFile(forReading: inputURL)
            let format = inputFile.processingFormat
            let targetFrames = AVAudioFramePosition(30.0 * format.sampleRate)
            var written: AVAudioFramePosition = 0
            let outputFile = try AVAudioFile(forWriting: dest, settings: format.settings)

            while written < targetFrames {
                let frameCount = AVAudioFrameCount(inputFile.length)
                guard frameCount > 0,
                      let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: frameCount) else {
                    return nil
                }
                try inputFile.read(into: buffer)
                let remaining = targetFrames - written
                if AVAudioFramePosition(buffer.frameLength) > remaining {
                    guard let sliced = AVAudioPCMBuffer(pcmFormat: buffer.format, frameCapacity: AVAudioFrameCount(remaining)),
                          let srcChannels = buffer.floatChannelData,
                          let dstChannels = sliced.floatChannelData else {
                        break
                    }
                    let count = Int(buffer.format.channelCount)
                    for ch in 0..<count {
                        memcpy(dstChannels[ch], srcChannels[ch], Int(remaining) * MemoryLayout<Float>.size)
                    }
                    sliced.frameLength = AVAudioFrameCount(remaining)
                    try outputFile.write(from: sliced)
                    break
                } else {
                    try outputFile.write(from: buffer)
                    written += AVAudioFramePosition(buffer.frameLength)
                }
                inputFile.framePosition = 0
            }
            return dest
        } catch {
            return nil
        }
    }
}

// MARK: - 5. Image Attachment Processor (Rich Media in Banner & Long-Press)

final class SPMImageProcessor: NotificationContentProcessor {
    let appGroupFallback: String
    init(appGroupFallback: String) { self.appGroupFallback = appGroupFallback }

    func process(identifier: String, content bestAttemptContent: UNMutableNotificationContent) async throws -> UNMutableNotificationContent {
        guard let imageURL = bestAttemptContent.userInfo["image"] as? String,
              !imageURL.isEmpty,
              let cached = await BarkImageCache.downloadAndCache(urlString: imageURL, appGroupFallback: appGroupFallback) else {
            return bestAttemptContent
        }

        // Copy to a unique temp file because iOS moves the attachment file out of place when presenting
        let ext = cached.fileURL.pathExtension.isEmpty ? "png" : cached.fileURL.pathExtension
        let copyDest = FileManager.default.temporaryDirectory
            .appendingPathComponent("itorah-img-\(UUID().uuidString).\(ext)")
        do {
            try FileManager.default.copyItem(at: cached.fileURL, to: copyDest)
            let attachment = try UNNotificationAttachment(
                identifier: "image",
                url: copyDest,
                options: [UNNotificationAttachmentOptionsTypeHintKey: cached.uti]
            )
            bestAttemptContent.attachments = [attachment]
        } catch {
            // Keep notification intact if attachment creation fails
        }
        return bestAttemptContent
    }
}

// MARK: - 6. Contact Avatar Icon Processor (Communication Notifications via INSendMessageIntent)

final class SPMIconProcessor: NotificationContentProcessor {
    let appGroupFallback: String
    init(appGroupFallback: String) { self.appGroupFallback = appGroupFallback }

    func process(identifier: String, content bestAttemptContent: UNMutableNotificationContent) async throws -> UNMutableNotificationContent {
        guard let iconURL = bestAttemptContent.userInfo["icon"] as? String,
              !iconURL.isEmpty,
              let cached = await BarkImageCache.downloadAndCache(urlString: iconURL, appGroupFallback: appGroupFallback) else {
            return bestAttemptContent
        }

        var nameComponents = PersonNameComponents()
        nameComponents.nickname = bestAttemptContent.title.isEmpty ? "iTorah" : bestAttemptContent.title

        let avatar = INImage(imageData: cached.data)
        let senderPerson = INPerson(
            personHandle: INPersonHandle(value: bestAttemptContent.threadIdentifier, type: .unknown),
            nameComponents: nameComponents,
            displayName: nameComponents.nickname,
            image: avatar,
            contactIdentifier: nil,
            customIdentifier: nil,
            isMe: false,
            suggestionType: .none
        )
        let mePerson = INPerson(
            personHandle: INPersonHandle(value: "", type: .unknown),
            nameComponents: nil,
            displayName: nil,
            image: nil,
            contactIdentifier: nil,
            customIdentifier: nil,
            isMe: true,
            suggestionType: .none
        )
        // Two recipients enable displaying subtitle on iOS Communication Notifications (exact upstream Bark pattern)
        let placeholderPerson = INPerson(
            personHandle: INPersonHandle(value: "", type: .unknown),
            nameComponents: nameComponents,
            displayName: nameComponents.nickname,
            image: avatar,
            contactIdentifier: nil,
            customIdentifier: nil
        )

        let intent = INSendMessageIntent(
            recipients: [mePerson, placeholderPerson],
            outgoingMessageType: .outgoingMessageText,
            content: bestAttemptContent.body,
            speakableGroupName: bestAttemptContent.subtitle.isEmpty ? nil : INSpeakableString(spokenPhrase: bestAttemptContent.subtitle),
            conversationIdentifier: bestAttemptContent.threadIdentifier.isEmpty ? identifier : bestAttemptContent.threadIdentifier,
            serviceName: nil,
            sender: senderPerson,
            attachments: nil
        )
        if !bestAttemptContent.subtitle.isEmpty {
            intent.setImage(avatar, forParameterNamed: \.speakableGroupName)
        }

        let interaction = INInteraction(intent: intent, response: nil)
        interaction.direction = .incoming
        do {
            try await interaction.donate()
            if let updated = try bestAttemptContent.updating(from: intent) as? UNMutableNotificationContent {
                return updated
            }
        } catch {
            // Gracefully preserve notification if Communication Notifications isn't granted
        }
        return bestAttemptContent
    }
}

/// Complete original Finb/Bark Notification Service Engine + iTorah Shortcuts Bridge Relay.
public enum BarkNotificationEngine {
    /// Installs the 32 built-in Bark `.caf` notification sounds into the shared App Group `Library/Sounds`
    /// so custom sounds and `call=1` extended ringtones work seamlessly in the app and extensions.
    public static func installBundledSoundsToSharedGroup(appGroupFallback: String = "group.com.itorah.shared") {
        guard let soundsDir = BarkSharedGroup.containerURL(fallback: appGroupFallback)?
            .appendingPathComponent("Library/Sounds", isDirectory: true) else {
            return
        }
        try? FileManager.default.createDirectory(at: soundsDir, withIntermediateDirectories: true)
        guard let urls = Bundle.module.urls(forResourcesWithExtension: "caf", subdirectory: "BarkSoundsResources")
            ?? Bundle.module.urls(forResourcesWithExtension: "caf", subdirectory: nil) else {
            return
        }
        for src in urls {
            let dest = soundsDir.appendingPathComponent(src.lastPathComponent)
            if !FileManager.default.fileExists(atPath: dest.path) {
                try? FileManager.default.copyItem(at: src, to: dest)
            }
        }
    }

    public static func process(
        identifier: String,
        content: UNMutableNotificationContent,
        appGroupFallback: String = "group.com.itorah.shared",
        darwinNotifyName: String = "com.itorah.shortcuts.hub.bridgeIncoming"
    ) async -> UNMutableNotificationContent {
        var best = content
        // Attach Bark category so Copy & Mute actions appear on every notification
        if best.categoryIdentifier.isEmpty {
            best.categoryIdentifier = "myNotificationCategory"
        }

        // Exact upstream Finb/Bark processor pipeline order:
        // ciphertext first (payload may be encrypted), icon last (heavy INSendMessageIntent)
        let processors: [NotificationContentProcessor] = [
            SPMCiphertextProcessor(appGroupFallback: appGroupFallback),
            SPMMarkdownProcessor(),
            LevelProcessor(),
            BadgeProcessor(),
            AutoCopyProcessor(),
            SPMMuteProcessor(appGroupFallback: appGroupFallback),
            SPMCallProcessor(appGroupFallback: appGroupFallback),
            SPMImageProcessor(appGroupFallback: appGroupFallback),
            SPMIconProcessor(appGroupFallback: appGroupFallback),
        ]

        for processor in processors {
            do {
                best = try await processor.process(identifier: identifier, content: best)
            } catch NotificationContentProcessorError.error(let fallbackContent) {
                best = fallbackContent
                break
            } catch {
                // Keep best attempt and continue remaining processors
            }
        }

        if persistBridgeEnvelopeIfPresent(userInfo: best.userInfo, appGroupFallback: appGroupFallback) {
            CFNotificationCenterPostNotification(
                CFNotificationCenterGetDarwinNotifyCenter(),
                CFNotificationName(darwinNotifyName as CFString),
                nil,
                nil,
                true
            )
        }
        return best
    }

    @discardableResult
    public static func persistBridgeEnvelopeIfPresent(
        userInfo: [AnyHashable: Any],
        appGroupFallback: String = "group.com.itorah.shared"
    ) -> Bool {
        let rawObject: Any?
        if let jsonString = userInfo["itorah_bridge"] as? String,
           let data = jsonString.data(using: .utf8) {
            rawObject = try? JSONSerialization.jsonObject(with: data)
        } else if let dict = userInfo["itorah_bridge"] as? [String: Any] {
            rawObject = dict
        } else {
            return false
        }
        guard let dict = rawObject as? [String: Any],
              let rawID = dict["id"] as? String else {
            return false
        }
        let id = rawID.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !id.isEmpty,
              let normalized = try? JSONSerialization.data(withJSONObject: dict) else {
            return false
        }
        let groupID = BarkSharedGroup.appGroupID(fallback: appGroupFallback)
        guard let root = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: groupID) else {
            return true
        }
        let dir = root.appendingPathComponent("iTorahBridgeInbox", isDirectory: true)
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let safeID = id.replacingOccurrences(of: "/", with: "_")
        let dest = dir.appendingPathComponent(safeID + ".json")
        if !FileManager.default.fileExists(atPath: dest.path) {
            try? normalized.write(to: dest, options: .atomic)
        }
        return true
    }
}
#endif
