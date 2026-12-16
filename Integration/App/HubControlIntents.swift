import AppIntents
import UserNotifications

@available(iOS 17.0, *)
public struct StartHubActivityIntent: AppIntent {
    public static let title: LocalizedStringResource = "Start Shortcuts Hub Live Activity"
    public static var openAppWhenRun: Bool = false
    @Parameter(title: "Shortcut Names (comma separated)") public var names: String

    public init() {}

    public func perform() async throws -> some IntentResult {
        try await HubActivityManager.shared.start(shortcuts: names.split(separator: ",").map(String.init))
        return .result()
    }
}

@available(iOS 17.0, *)
public struct StopHubActivityIntent: AppIntent {
    public static let title: LocalizedStringResource = "Stop Shortcuts Hub Live Activity"
    public static var openAppWhenRun: Bool = false

    public init() {}

    public func perform() async throws -> some IntentResult {
        await HubActivityManager.shared.stop()
        return .result()
    }
}

@available(iOS 17.0, *)
public struct HubAutomationAcknowledgedIntent: AppIntent {
    public static let title: LocalizedStringResource = "Acknowledge Shortcuts Hub Automation"
    public static var openAppWhenRun: Bool = false

    @Parameter(title: "Notification Identifier")
    public var notificationIdentifier: String?

    public init() {}
    public init(notificationIdentifier: String?) {
        self.notificationIdentifier = notificationIdentifier
    }

    public func perform() async throws -> some IntentResult {
        await HubNotificationCleanup.removeDeflection(identifier: notificationIdentifier)
        return .result()
    }
}
