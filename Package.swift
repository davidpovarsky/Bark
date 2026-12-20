// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "BarkPushEngine",
    defaultLocalization: "en",
    platforms: [.iOS("27.0")],
    products: [
        .library(
            name: "BarkPushEngine",
            targets: ["BarkPushEngine"]
        ),
        .library(
            name: "BarkNotificationProcessors",
            targets: ["BarkNotificationProcessors"]
        ),
    ],
    dependencies: [
        .package(
            url: "https://github.com/davidpovarsky/iTorahShortcutsKit.git",
            revision: "954ef5d2531969809ec107baa424b60134fd926d"
        ),
    ],
    targets: [
        .target(
            name: "BarkPushEngine",
            dependencies: [
                .product(name: "iTorahShortcutsKit", package: "iTorahShortcutsKit"),
            ],
            path: "Integration/App",
            exclude: [
                "ShortcutsHubBridgeView.swift",
                "ShortcutsHubNavigation.swift",
            ],
            sources: [
                "iTorahPairingClient.swift",
                "ITorahBridgeRelay.swift",
                "HubSharedActivity.swift",
                "HubActivityManager.swift",
                "HubControlIntents.swift",
                "HubNotificationCleanup.swift",
            ]
        ),
        .target(
            name: "BarkNotificationProcessors",
            dependencies: [],
            path: "NotificationServiceExtension/Processor",
            exclude: [
                "ArchiveProcessor.swift",
                "CallProcessor.swift",
                "CiphertextProcessor.swift",
                "IconProcessor.swift",
                "ImageDownloader.swift",
                "ImageProcessor.swift",
                "MarkdownProcessor.swift",
                "MuteProcessor.swift",
                "NotificationContentProcessor.swift",
            ],
            sources: [
                "LevelProcessor.swift",
                "BadgeProcessor.swift",
                "AutoCopyProcessor.swift",
                "BarkNotificationEngineSPM.swift",
            ],
            resources: [
                .copy("BarkSoundsResources"),
            ]
        ),
    ],
    swiftLanguageModes: [.v5]
)
