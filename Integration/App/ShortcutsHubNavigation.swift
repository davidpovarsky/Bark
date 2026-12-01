import SwiftUI
import UIKit

/// Bark-owned entry point; Deflector's original MainView remains vendor-owned.
@available(iOS 26.0, *)
enum ShortcutsHubNavigation {
    static func makeController() -> UIViewController {
        let controller = UIHostingController(rootView: MainView())
        controller.title = "קיצורים"
        controller.navigationItem.rightBarButtonItem = UIBarButtonItem(
            title: "MCP",
            image: UIImage(systemName: "arrow.triangle.2.circlepath.circle"),
            primaryAction: UIAction { [weak controller] _ in
                let bridgeController = UIHostingController(rootView: ShortcutsHubBridgeView())
                bridgeController.title = "iTorah Bridge & MCP"
                let sheet = UINavigationController(rootViewController: bridgeController)
                bridgeController.navigationItem.rightBarButtonItem = UIBarButtonItem(
                    systemItem: .done,
                    primaryAction: UIAction { [weak sheet] _ in
                        sheet?.dismiss(animated: true)
                    }
                )
                controller?.present(sheet, animated: true)
            }
        )
        let nav = UINavigationController(rootViewController: controller)
        nav.tabBarItem = UITabBarItem(
            title: "קיצורים",
            image: UIImage(systemName: "square.grid.2x2"),
            tag: 3
        )
        return nav
    }
}
