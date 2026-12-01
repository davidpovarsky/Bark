// swift-tools-version: 6.0
import PackageDescription
let package = Package(
    name: "iTorahShortcutsKit",
    defaultLocalization: "en",
    platforms: [.iOS("27.0")],
    products: [.library(name: "iTorahShortcutsKit", targets: ["iTorahShortcutsKit"])],
    targets: [.target(name:"iTorahShortcutsKit", resources:[.process("Resources")], linkerSettings:[.linkedLibrary("sqlite3")])],
    swiftLanguageModes: [.v5]
)
