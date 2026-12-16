#if SWIFT_PACKAGE
import Foundation
@_exported import UIKit
@_exported import UserNotifications

public protocol NotificationContentProcessor {
    func process(identifier: String, content bestAttemptContent: UNMutableNotificationContent) async throws -> UNMutableNotificationContent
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

/// Runs the original upstream Finb/Bark Realm-free processors (level, badge, autoCopy)
/// plus iTorah bridge inbox persistence for any host Notification Service Extension.
public enum BarkNotificationEngine {
    public static func process(
        identifier: String,
        content: UNMutableNotificationContent,
        appGroupFallback: String = "group.com.itorah.shared",
        darwinNotifyName: String = "com.itorah.shortcuts.hub.bridgeIncoming"
    ) async -> UNMutableNotificationContent {
        var best = content
        let processors: [NotificationContentProcessor] = [
            LevelProcessor(),
            BadgeProcessor(),
            AutoCopyProcessor(),
        ]
        for processor in processors {
            if let updated = try? await processor.process(identifier: identifier, content: best) {
                best = updated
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
        let groupID = (Bundle.main.infoDictionary?["iTorahShortcutsAppGroup"] as? String)
            .flatMap { $0.isEmpty ? nil : $0 } ?? appGroupFallback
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
