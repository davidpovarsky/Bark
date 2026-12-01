#!/usr/bin/env python3
"""Generate build-time overlays; do not commit generated upstream modifications."""
from pathlib import Path
import plistlib
import shutil

root = Path(__file__).resolve().parents[2]
widget = root / 'Widget'
app = root / 'Bark'
integration = root / 'Integration'
# Select the public HTTPS Oracle Bark server for fresh installs without changing
# existing users' saved server choices. This patch is generated at build time.
server_manager = root / 'Common' / 'ServerManager.swift'
server_code = server_manager.read_text(encoding='utf-8')
upstream_server = 'let defaultServer = "https://api.day.app"'
private_server = 'let defaultServer = "https://torah-social.tail0a6c7d.ts.net:10000/itorah-push"'
assert upstream_server in server_code or private_server in server_code, 'Upstream default server changed'
server_manager.write_text(server_code.replace(upstream_server, private_server), encoding='utf-8')
shutil.copyfile(integration / 'Widget' / 'ShortcutsHubWidgets.swift', widget / 'ShortcutsHubWidgets.generated.swift')
shutil.copyfile(integration / 'App' / 'HubSharedActivity.swift', widget / 'HubSharedActivity.generated.swift')

bundle = widget / 'WidgetBundle.swift'
original = bundle.read_text(encoding='utf-8')
needle = '        RecentMessagesWidget()'
assert original.count(needle) == 1, 'Upstream widget changed'
if 'HubLiveActivityWidget()' not in original:
    original = original.replace(needle, needle + '\n        if #available(iOS 17.0, *) {\n            HubShortcutWidget()\n            HubLiveActivityWidget()\n        }')
    bundle.write_text(original, encoding='utf-8')

info = app / 'Info.plist'
with info.open('rb') as f:
    data = plistlib.load(f)
data['NSSupportsLiveActivities'] = True
data.setdefault('iTorahShortcutsAppGroup', 'group.com.itorah.shortcuts.hub')
with info.open('wb') as f:
    plistlib.dump(data, f, sort_keys=False)

# The Bark app uses explicit PBX groups, unlike the filesystem-synced Widget target.
# Inject generated app source references and iTorahShortcutsKit package at build time only.
project = root / 'Bark.xcodeproj' / 'project.pbxproj'
pbx = project.read_text(encoding='utf-8')
# iTorahShortcutsKit and Deflector require iOS 27.0 SDK deployment compatibility.
import re
pbx, target_count = re.subn(r'IPHONEOS_DEPLOYMENT_TARGET = (?:15[.]0|17[.]0|26[.]0|26[.]2|27[.]0);', 'IPHONEOS_DEPLOYMENT_TARGET = 27.0;', pbx)
assert target_count >= 10, f'Expected Bark deployment settings, found {target_count}'

pkg_ref_id = 'A1B2C3D4E5F607182930AD01'
pkg_prod_id = 'A1B2C3D4E5F607182930AE01'
pkg_build_id = 'A1B2C3D4E5F607182930AF01'
if pkg_ref_id not in pbx:
    pkg_marker = '06C777D12ECF05990032A044 /* XCRemoteSwiftPackageReference "swift-markdown" */,'
    assert pbx.count(pkg_marker) == 1, 'Expected swift-markdown package reference'
    pbx = pbx.replace(
        pkg_marker,
        pkg_marker + f'\n\t\t\t\t{pkg_ref_id} /* XCLocalSwiftPackageReference "Integration/Packages/iTorahShortcutsKit" */,'
    )
    end_remote_marker = '/* End XCRemoteSwiftPackageReference section */'
    assert pbx.count(end_remote_marker) == 1
    pbx = pbx.replace(
        end_remote_marker,
        end_remote_marker
        + f'\n\n/* Begin XCLocalSwiftPackageReference section */\n'
        + f'\t\t{pkg_ref_id} /* XCLocalSwiftPackageReference "Integration/Packages/iTorahShortcutsKit" */ = {{\n'
        + f'\t\t\tisa = XCLocalSwiftPackageReference;\n'
        + f'\t\t\trelativePath = Integration/Packages/iTorahShortcutsKit;\n'
        + f'\t\t}};\n'
        + f'/* End XCLocalSwiftPackageReference section */'
    )
    end_prod_marker = '/* End XCSwiftPackageProductDependency section */'
    assert pbx.count(end_prod_marker) == 1
    pbx = pbx.replace(
        end_prod_marker,
        f'\t\t{pkg_prod_id} /* iTorahShortcutsKit */ = {{\n'
        + f'\t\t\tisa = XCSwiftPackageProductDependency;\n'
        + f'\t\t\tpackage = {pkg_ref_id} /* XCLocalSwiftPackageReference "Integration/Packages/iTorahShortcutsKit" */;\n'
        + f'\t\t\tproductName = iTorahShortcutsKit;\n'
        + f'\t\t}};\n'
        + end_prod_marker
    )
    pbx = pbx.replace(
        '/* End PBXBuildFile section */',
        f'\t\t{pkg_build_id} /* iTorahShortcutsKit in Frameworks */ = {{isa = PBXBuildFile; productRef = {pkg_prod_id} /* iTorahShortcutsKit */; }};\n/* End PBXBuildFile section */'
    )
    fw_marker = '06C777D32ECF05990032A044 /* Markdown in Frameworks */,'
    assert pbx.count(fw_marker) == 1, 'Expected Markdown framework reference in Bark target'
    pbx = pbx.replace(fw_marker, fw_marker + f'\n\t\t\t\t{pkg_build_id} /* iTorahShortcutsKit in Frameworks */,')

marker = '0661A543204FDA4100965E4E /* AppDelegate.swift in Sources */'
assert pbx.count(marker) >= 2, 'AppDelegate source reference changed'
files = [
    ('HubSharedActivity', 'A1B2C3D4E5F607182930AB01', 'A1B2C3D4E5F607182930AC01'),
    ('HubActivityManager', 'A1B2C3D4E5F607182930AB02', 'A1B2C3D4E5F607182930AC02'),
    ('HubControlIntents', 'A1B2C3D4E5F607182930AB03', 'A1B2C3D4E5F607182930AC03'),
    ('DeflectorAutomationDetect', 'A1B2C3D4E5F607182930AB04', 'A1B2C3D4E5F607182930AC04'),
    ('HubNotificationCleanup', 'A1B2C3D4E5F607182930AB05', 'A1B2C3D4E5F607182930AC05'),
    ('ITorahBridgeRelay', 'A1B2C3D4E5F607182930AB06', 'A1B2C3D4E5F607182930AC06'),
    ('ShortcutsHubBridgeView', 'A1B2C3D4E5F607182930AB07', 'A1B2C3D4E5F607182930AC07'),
    ('HostBindings', 'A1B2C3D4E5F607182930AB08', 'A1B2C3D4E5F607182930AC08'),
]
original_automation = root / 'Vendor' / 'Deflector' / 'Deflector' / 'Deflector' / 'AppIntents' / 'SystemIntents' / 'SystemAutomationDetectIntent.swift'
assert original_automation.exists(), 'Deflector automation callback moved upstream'
host_bindings_template = integration / 'Packages' / 'iTorahShortcutsKit' / 'HostIntegration' / 'HostBindings.swift.template'
assert host_bindings_template.exists(), 'iTorahShortcutsKit HostBindings template missing'
# Keep vendor code byte-for-byte identical; materialize only into generated app source.

for name, file_id, build_id in files:
    generated = app / (name + '.generated.swift')
    if name == 'DeflectorAutomationDetect':
        source = original_automation
    elif name == 'HostBindings':
        source = host_bindings_template
    else:
        source = integration / 'App' / (name + '.swift')
    shutil.copyfile(source, generated)
    if name == 'DeflectorAutomationDetect':
        content = generated.read_text(encoding='utf-8')
        content = content.replace('struct SystemAutomationDetectIntent: AppIntent {', '@available(iOS 26.0, *)\nstruct SystemAutomationDetectIntent: AppIntent {')
        old_cleanup = 'UNUserNotificationCenter.current().removeAllDeliveredNotifications()'
        assert content.count(old_cleanup) == 1, 'Deflector callback cleanup changed upstream; inspect before integration'
        content = content.replace(old_cleanup, 'await HubNotificationCleanup.removeDeflection()')
        generated.write_text(content, encoding='utf-8')
    elif name == 'HostBindings':
        content = generated.read_text(encoding='utf-8')
        assert '@Property(' in content, 'HostBindings @Property markers changed upstream'
        content = content.replace('@Property(', '@AppIntents.EntityProperty(')
        perform_anchor = '        let b=iTorahBridge.shared\n'
        assert content.count(perform_anchor) == 1, 'HostBindings perform() anchor changed'
        content = content.replace(perform_anchor, '        await ITorahBridgeRelay.drainInbox()\n' + perform_anchor)
        complete_anchor = '        case .complete:\n            row=try await b.complete(id:try await selected().id,payload:try await envelope(),files:files ?? [])\n'
        assert content.count(complete_anchor) == 1, 'HostBindings .complete anchor changed'
        content = content.replace(complete_anchor, complete_anchor + '            await ITorahBridgeRelay.reportOutcome(row)\n')
        fail_anchor = '        case .fail:\n            row=try await b.fail(id:try await selected().id,reason:reason ?? "Shortcut reported failure")\n'
        assert content.count(fail_anchor) == 1, 'HostBindings .fail anchor changed'
        content = content.replace(fail_anchor, fail_anchor + '            await ITorahBridgeRelay.reportOutcome(row)\n')
        generated.write_text(content, encoding='utf-8')
    if file_id in pbx:
        continue
    # Add to PBXFileReference and PBXBuildFile sections, Bark group and Bark target Sources.
    pbx = pbx.replace('/* End PBXFileReference section */', f'\t\t{file_id} /* {name}.generated.swift */ = {{isa = PBXFileReference; lastKnownFileType = sourcecode.swift; path = {name}.generated.swift; sourceTree = "<group>"; }};\n/* End PBXFileReference section */')
    pbx = pbx.replace('/* End PBXBuildFile section */', f'\t\t{build_id} /* {name}.generated.swift in Sources */ = {{isa = PBXBuildFile; fileRef = {file_id} /* {name}.generated.swift */; }};\n/* End PBXBuildFile section */')
    group_needle = '0661A542204FDA4100965E4E /* AppDelegate.swift */,'
    assert pbx.count(group_needle) == 1
    pbx = pbx.replace(group_needle, group_needle + f'\n\t\t\t\t{file_id} /* {name}.generated.swift */,')
    sources_needle = marker + ','
    assert pbx.count(sources_needle) == 1
    pbx = pbx.replace(sources_needle, sources_needle + f'\n\t\t\t\t{build_id} /* {name}.generated.swift in Sources */,')
project.write_text(pbx, encoding='utf-8')

# Hook Bark AppDelegate and NotificationServiceExtension into iTorahBridgeRelay without editing vendor sources cleanly in Git.
app_delegate_path = app / 'AppDelegate.swift'
ad = app_delegate_path.read_text(encoding='utf-8')
if 'ITorahBridgeRelay' not in ad:
    assert 'import UserNotifications\n' in ad
    ad = ad.replace('import UserNotifications\n', 'import UserNotifications\nimport iTorahShortcutsKit\n', 1)
    launch_anchor = '        initialPendingMessagesTask = Task {\n            await processPendingMessages()\n        }'
    assert ad.count(launch_anchor) == 1, 'AppDelegate launch anchor changed'
    ad = ad.replace(
        launch_anchor,
        launch_anchor
        + '\n        CFNotificationCenterAddObserver(\n'
        + '            notificationCenter,\n'
        + '            nil,\n'
        + '            { _, _, _, _, _ in\n'
        + '                Task { await ITorahBridgeRelay.drainInbox() }\n'
        + '            },\n'
        + '            ITorahBridgeRelay.darwinIncomingName as CFString,\n'
        + '            nil,\n'
        + '            .deliverImmediately\n'
        + '        )\n'
        + '        Task {\n'
        + '            await ITorahBridgeRelay.drainInbox()\n'
        + '        }'
    )
    remote_anchor = '    func application(_ application: UIApplication, didReceiveRemoteNotification userInfo: [AnyHashable: Any], fetchCompletionHandler completionHandler: @escaping (UIBackgroundFetchResult) -> Void) {'
    assert ad.count(remote_anchor) == 1, 'AppDelegate didReceiveRemoteNotification anchor changed'
    ad = ad.replace(
        remote_anchor,
        remote_anchor
        + '\n        if userInfo["itorah_bridge"] != nil {\n'
        + '            let isDelete = (userInfo["delete"] as? String) == "1"\n'
        + '            Task {\n'
        + '                await ITorahBridgeRelay.ingestIfPresent(userInfo: userInfo)\n'
        + '                if !isDelete {\n'
        + '                    completionHandler(.newData)\n'
        + '                }\n'
        + '            }\n'
        + '            if !isDelete { return }\n'
        + '        }'
    )
    present_anchor = '    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification) async -> UNNotificationPresentationOptions {\n        return .alert\n    }'
    assert ad.count(present_anchor) == 1, 'AppDelegate willPresent anchor changed'
    ad = ad.replace(
        present_anchor,
        '    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification) async -> UNNotificationPresentationOptions {\n'
        + '        await ITorahBridgeRelay.ingestIfPresent(userInfo: notification.request.content.userInfo)\n'
        + '        if let options = await iTorahBridge.shared.presentationOptions(for: notification) {\n'
        + '            return options\n'
        + '        }\n'
        + '        return .alert\n'
        + '    }'
    )
    app_delegate_path.write_text(ad, encoding='utf-8')

nse_path = root / 'NotificationServiceExtension' / 'NotificationService.swift'
nse = nse_path.read_text(encoding='utf-8')
if 'iTorahBridgeInbox' not in nse:
    nse_anchor = '            // 处理完后交付推送\n            contentHandler(bestAttemptContent)'
    assert nse.count(nse_anchor) == 1, 'NotificationService delivery anchor changed'
    nse_injection = '''            if let rawBridge = bestAttemptContent.userInfo["itorah_bridge"] as? String,
               let bridgeData = rawBridge.data(using: .utf8),
               let obj = (try? JSONSerialization.jsonObject(with: bridgeData)) as? [String: Any],
               let reqID = obj["id"] as? String,
               !reqID.isEmpty,
               let container = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: "group.com.itorah.shortcuts.hub") {
                let inbox = container.appendingPathComponent("iTorahBridgeInbox", isDirectory: true)
                try? FileManager.default.createDirectory(at: inbox, withIntermediateDirectories: true)
                let dest = inbox.appendingPathComponent(reqID.replacingOccurrences(of: "/", with: "_") + ".json")
                if !FileManager.default.fileExists(atPath: dest.path) {
                    try? bridgeData.write(to: dest, options: .atomic)
                }
                CFNotificationCenterPostNotification(
                    CFNotificationCenterGetDarwinNotifyCenter(),
                    CFNotificationName("com.itorah.shortcuts.hub.bridgeIncoming" as CFString),
                    nil,
                    nil,
                    true
                )
            }
'''
    nse = nse.replace(nse_anchor, nse_injection + nse_anchor)
    nse_path.write_text(nse, encoding='utf-8')

# Compile selected original Deflector files, not reimplemented copies.
# The widget target uses Xcode's filesystem-synchronized Widget directory.
originals = {
    'DeflectionService': 'Shared/Models/Services/DeflectionService.swift',
    'SendDeflectionNotificationIntent': 'Shared/AppIntents/SendDeflectionNotificationIntent.swift',
    'UserNotificationSupport': 'Shared/Models/Supports/UserNotificationSupport.swift',
}
for name, relative in originals.items():
    upstream = root / 'Vendor' / 'Deflector' / 'Deflector' / relative
    assert upstream.exists(), f'Deflector upstream path changed: {relative}'
    output = widget / (name + '.upstream.generated.swift')
    shutil.copyfile(upstream, output)
    if name == 'DeflectionService':
        content = output.read_text(encoding='utf-8')
        needle = 'content.title = "Deflection"'
        assert content.count(needle) == 1, 'Deflector notification creation changed upstream; inspect before integration'
        content = content.replace(needle, needle + '\n        content.userInfo[ "shortcutsHub.origin" ] = "Deflector"')
        output.write_text(content, encoding='utf-8')

print('Generated app, widget, ActivityKit, intent and original Deflector source overlays.')
