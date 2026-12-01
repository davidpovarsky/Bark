#!/usr/bin/env python3
"""Materialize iTorah-only registration, pairing UI, and ordinary notification permissions."""
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
def change(file, old, new):
    p=ROOT/file
    s=p.read_text()
    assert s.count(old)==1, f"Unexpected source: {file}"
    p.write_text(s.replace(old,new))

manager=ROOT/"Common/ServerManager.swift"
assert "enum ITorahPairingClient" not in manager.read_text()
change("Common/ServerManager.swift", "let apis = servers.map { server in\n            BarkApi.provider.request(",
"""let apis = servers.map { server -> Observable<(Server, String?)> in
            if ITorahPairingClient.manages(server.address) {
                return ITorahPairingClient.register(server, token: token)
            }
            return BarkApi.provider.request(""")
manager.write_text(manager.read_text()+"\n"+(ROOT/"Integration/App/iTorahPairingClient.swift").read_text())
# Explicit ordinary notification permission; the iTorah profile lacks Critical Alerts.
change("Common/Client.swift","[.alert, .sound, .badge, .criticalAlert]","[.alert, .sound, .badge]")
home="Controller/HomeViewController.swift"
change(home,"    private let scrollView: UIScrollView = {","    private var shownPairingCode: String?\n    private let scrollView: UIScrollView = {")
change(home,"        if settings.criticalAlertSetting == .disabled {\n            return .criticalAlert\n        }\n","")
change(home,"settings.authorizationStatus == .denied || settings.criticalAlertSetting == .disabled","settings.authorizationStatus == .denied")
change(home,"[.alert, .sound, .badge, .criticalAlert]","[.alert, .sound, .badge]")
change(home,"    private func bindAppLifecycle() {\n",'''    private func bindAppLifecycle() {
        NotificationCenter.default.rx.notification(ITorahPairingClient.updateNotification)
            .observe(on: MainScheduler.instance)
            .subscribe(onNext: { [weak self] _ in
                self?.showITorahPairingIfNeeded()
            }).disposed(by: rx.disposeBag)
''')
change(home,"    override func bindViewModel() {\n",'''    override func viewDidAppear(_ animated: Bool) {
        super.viewDidAppear(animated)
        showITorahPairingIfNeeded()
    }

    private func showITorahPairingIfNeeded(force: Bool = false) {
        let server = ServerManager.shared.currentServer
        guard ITorahPairingClient.manages(server.address), server.key.isEmpty,
              let code = ITorahPairingClient.pendingCode, viewIfLoaded?.window != nil,
              presentedViewController == nil,
              force || shownPairingCode != code else { return }
        shownPairingCode = code
        let hebrew = Locale.preferredLanguages.first?.hasPrefix("he") == true
        let message = hebrew
            ? "קוד החיבור שלך: \\(code)\\nאשר את הקוד בשרת iTorah ולאחר מכן לחץ על רענון. אין צורך ב-VPN."
            : "Your pairing code: \\(code)\\nApprove this code on your iTorah server, then tap Refresh. No VPN is required."
        let alert = UIAlertController(title: hebrew ? "חיבור לשרת iTorah" : "Pair with iTorah", message: message, preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: hebrew ? "רענון" : "Refresh", style: .default) { [weak self] _ in
            self?.shownPairingCode = nil
            ServerManager.shared.syncAllServers()
        })
        alert.addAction(UIAlertAction(title: hebrew ? "אחר כך" : "Later", style: .cancel))
        present(alert, animated: true)
    }

    override func bindViewModel() {
''')
change(home,"            self.testExampleRelay.accept(type)",'''            let server = ServerManager.shared.currentServer
            if ITorahPairingClient.manages(server.address), server.key.isEmpty {
                if ITorahPairingClient.pendingCode != nil {
                    self.showITorahPairingIfNeeded(force: true)
                } else if Client.shared.deviceToken.value != nil {
                    ServerManager.shared.syncAllServers()
                } else {
                    UIApplication.shared.registerForRemoteNotifications()
                }
                return
            }
            self.testExampleRelay.accept(type)''')
model="Controller/HomeViewModel.swift"
change(model,"        switch type {\n        case .get:\n            components.path",'''        let requestType: ExampleType = ITorahPairingClient.manages(server.address) ? .json : type
        switch requestType {
        case .get:
            components.path''')
change(model,"        switch type {\n        case .get:\n            return \"curl -X GET",'''        let requestType: ExampleType = ITorahPairingClient.manages(server.address) ? .json : type
        switch requestType {
        case .get:
            return "curl -X GET''')
# Existing Bark intents receive an address+key; send managed requests as JSON body
# and reject features that depend on unprovisioned capabilities.
for file in ("Bark/Intents/PushToCurrentIntent.swift","Bark/Intents/PushToOtherIntent.swift"):
    change(file,'''        let response = await AF.request(address, method: .post, parameters: params, encoding: JSONEncoding.default)''','''        var destination = address
        let endpoint = ITorahPairingClient.endpoint
        if address.absoluteString.hasPrefix(endpoint + "/") {
            let key = String(address.absoluteString.dropFirst(endpoint.count + 1))
            guard key.range(of: "^[a-f0-9]{64}$", options: .regularExpression) != nil,
                  let managedURL = URL(string: endpoint + "/push"),
                  !isCritical, !isCall, icon == nil, volume == nil else {
                return .result(value: false)
            }
            params["device_key"] = key
            destination = managedURL
        }
        let response = await AF.request(destination, method: .post, parameters: params, encoding: JSONEncoding.default)''')
print("iTorah pairing and ordinary notification permission overlay materialized")
