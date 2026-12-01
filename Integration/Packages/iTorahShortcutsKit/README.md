# iTorahShortcutsKit

Shared local-first Swift package for notification-triggered Shortcuts on iOS/iPadOS 27+. **One discoverable App Intent: iTorah Bridge.** No push backend. Lab version 0.12.0/build 12.

## Integration

Add the iTorahShortcutsKit library product to an iOS 27+ host. Generate the single host binding source (do not add the template itself to the package target):

    python3 HostIntegration/install.py /path/to/Host/Sources

Add HostBindings.swift to the host application target. This deliberately compiles AppEntity and AppIntent metadata in the host module, matching the original physical-device-accepted Lab V7 architecture. The package remains the sole implementation of storage, lifecycle, notification and data APIs. Do not also register a separate package action. Use iTorahHostBridge.submit to construct the native linked identifiers automatically.

Forward the host's existing UNUserNotificationCenterDelegate willPresent callback. Use returned options only for bridge notifications; preserve host handling of unrelated notifications:

    if let options = await iTorahBridge.shared.presentationOptions(for: notification) {
        return options
    }
    return existingHostPresentationOptions

Request notification permission in an appropriate UI. For avatar support enable Communication Notifications on the host identifier/profile and include INSendMessageIntent in NSUserActivityTypes. Avatar conversion verifies the associated identifiers; allowOrdinaryFallback is an explicit option. Hidden foreground is experimental; passive does not guarantee automation or no system UI. Personal automations require user configuration.

The optional BridgeDiagnosticsView is a SwiftUI component. The package includes English and Hebrew resources; merge intent label translations into the host's Localizable.strings/catalog if needed.

## Submitting data

The host provides real data, not a fixed example. BridgePayload accepts text, AttributedString, JSON, Int, Double, Bool, Date, duration seconds, URLs, native IntentPerson and PlaceDescriptor, and custom objects. Files are supplied separately.

    var payload = BridgePayload()
    payload.text = "Report ready"
    payload.richText = try BridgePayload.formatted("**Hello**")
    payload.json = #"{"priority":2,"enabled":true}"#
    payload.integer = 42
    let file = IntentFile(fileURL: documentURL, filename: "report.pdf", type: .pdf)
    let request = try await iTorahHostBridge.submit(
        BridgeSubmission(action: "Process report",
                         body: "Report ready",
                         delivery: .silent,
                         payload: payload),
        files: [file]
    )

Map domain models into BridgeObject(kind:title:notes:json:...). Each object has a unique ID and optional parentID, supporting arbitrary hierarchies. The root entity exposes objects, tasks, events, nestedObjects, children and EntityCollection. Every notification links exactly one native root entity. Other objects remain inside the root; multiple direct associations were removed after a physical iPad regression. Contacts/locations are caller-supplied data, not implicit reads of personal data.

## Shortcuts

Automation: When notification from this app. Run immediately (subject to system settings). Add iTorah Bridge.

- Receive request: set Request to Notification → Associated Content (the native iTorah Request entity). Receive exposes the native request, Remove notification, and optional shortcut routing fields. Remove notification defaults to true. Title, subtitle and body are independent presentation fields, never correlation data. The required host-local native parameter resolves by its immutable ID; Receive ignores stale secondary text. For Send or explicit legacy-ID recovery in non-receive modes, the query offers a non-persistent New request / explicit ID sentinel; this never selects or acknowledges a stored request. Never guess the newest request.
- Choose the returned entity's properties directly: Text, Rich Text, JSON / Dictionary, Duration, URLs, Contacts, Locations, Images, Documents, Audio, Video, All Files, Objects, Nested objects, Object collection, etc. JSON is a validated string; use Apple's Get Dictionary from Input to obtain a Shortcuts dictionary.
- Process the input. To return a result, add another instance of the SAME action in Return result mode; pass the original whole request and bind Files, Text and any other desired data.
- Read request refreshes the status. Result and Returned files access the persisted results. Report failure stores a reason. Cancel scheduled request cancels pending requests. Remove notification can retry cleanup of acknowledged/terminal requests or delete a kept notification.
- Send request schedules a new request. Avoid using this operation in an automation watching the same app unless deliberately generating subsequent events.

All seven modes return iTorahRequestEntity. The conditional parameter summary exposes only relevant fields. There are no Get actions. Other intents already owned by a production app are outside the package.

## Optional shortcut routing

A host can specify `BridgeSubmission(shortcutRoute: .init(name: "Process report", input: .files), ...)` alongside the actual BridgePayload and files (use the declaration's parameter order). The route is stored with the exact UUID, never displayed in the notification. The single Bridge action exposes optional Target shortcut name and Shortcut input type in Receive and Send modes. In Receive, blank fields inherit the sender's route; an explicit target or type overrides the supplied route. With no route the normal Receive flow is unchanged. A target without explicit input defaults to the entire native request. No input is a separate deliberate choice.

The returned iTorah Request has Target shortcut name, Has shortcut target, Shortcut input type and a lazy Shortcut input union property. The selected value remains a native entity, string, attributed string, number, Boolean, date, duration, URL list, contact list, location list, IntentFile array or object array. JSON is a validated string. Images/documents/audio/video and task/event/nested selectors filter the request. All data remains available through the original properties. A missing selected type or missing target is rejected before acknowledgment/removal. Existing rows lacking the optional route field decode normally.

Recommended notification automation:
1. iTorah Bridge / Receive request, Request = Notification → Associated Content, Remove notification = on.
2. If Has shortcut target is true, use Apple's built-in Run Shortcut action. Bind the target to Target shortcut name (if the picker does not accept text by name, use Get My Shortcuts, filter for exact name and require exactly one match; do not pick an arbitrary match).
3. Bind Input to Shortcut input, or directly to the entire request / any specific typed property or other Shortcuts variable. The destination uses Shortcut Input. For a No input route, omit input. A fixed target can be chosen instead of dynamic routing.
4. Optionally return the destination's result with the same iTorah Bridge action in Return result mode. Use the original request as Request and pass text/files to the corresponding fields.

Use only shortcuts the user explicitly authorizes (an allowlist in the automation is recommended); avoid routing to the dispatcher itself. Missing target names should stop the automation. The SDK does not execute shortcuts directly, open URL schemes, or use the clipboard. It returns routing information; Apple controls actual execution, permissions and input conversions. Direct union-property consumption and dynamic target selection in the actual Shortcuts editor require physical-device verification. The selector chooses content from the request; arbitrary external variables may be passed directly to Apple's Run Shortcut Input field.

## Persistence and security

SQLite WAL with BEGIN IMMEDIATE transactions stores per-request rows; exact UUIDs are scoped to the current host bundle. Files are separate, copied in 256 KiB chunks for file URLs and verified by SHA-256 on retrieval. Do not mutate original returned input URLs; return processed files as separate results. The file-return property does not delete stored files on completion.

Defaults: 128 MiB total and 64 files per input/result. Override host Info.plist keys iTorahShortcutsMaxFileBytes and iTorahShortcutsMaxFiles. Payload encoding capped at 8 MiB. Large data uses deferred properties; EntityCollection stores identifiers. OS limits still apply. These storage limits do not serialize executions.

Default storage: Application Support/iTorahShortcutsKit/<host bundle ID>. Optional host Info.plist iTorahShortcutsAppGroup selects an entitled group container. Missing entitlement/container is an error. Namespacing remains per bundle, and an app cannot remove notifications of another app. The group is not a security boundary between apps that share it.

Receive records acknowledgment transactionally before exact verified removal. Duplicate receive is rejected. After interrupted cleanup use Remove notification for the exact request; complete can follow a kept notification. prune(terminalBefore:) explicitly deletes old terminal non-visible requests. Unfinished records are retained. Host OS file protection applies; pre-first-unlock operation is not guaranteed.

## Compatibility and acceptance

The Lab uses a new SQLite journal; old V7 JSON records remain untouched. Old shortcuts must be updated to the single action. The signed Lab reuses the existing Ad Hoc bundle/profile. No production apps have been changed. Test on physical iPad for real notification automation, native property picker, background and lock behavior, parallel automations, app group entitlement and locale.

See Examples/NotificationLab for sample host, simulator harness and AppIntentsTesting suite. Run xcodegen generate in the example folder, then xcodebuild with a suitable simulator destination.
