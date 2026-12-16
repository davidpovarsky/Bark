import ActivityKit
import Foundation

@available(iOS 17.0, *)
public struct HubActivityAttributes: ActivityAttributes {
    public struct ContentState: Codable, Hashable {
        public var shortcuts: [String]
        public init(shortcuts: [String]) {
            self.shortcuts = shortcuts
        }
    }
    public var title: String
    public init(title: String) {
        self.title = title
    }
}
