import Foundation
import AppIntents
import UserNotifications
import Intents
import UniformTypeIdentifiers
import UIKit

/// The single source of truth shared by the host app, its delegate and the App Intent.
/// No network access or push service is used.
public actor iTorahBridge {
    public static let shared=iTorahBridge()
    public static let prefix="com.itorah.shortcuts.trigger."
    private let center=UNUserNotificationCenter.current()
    private var cachedStore:BridgeStore?
    private func store()throws->BridgeStore {
        if let cachedStore{return cachedStore}
        let s=try BridgeStore();cachedStore=s;return s
    }
    public static func reference(_ id:String)->String {
        "iT-"+String(id.replacingOccurrences(of:prefix,with:"").replacingOccurrences(of:"-",with:"").prefix(16)).uppercased()
    }
    public func requestAuthorization()async throws->Bool {try await center.requestAuthorization(options:[.alert,.sound,.badge])}
    public func authorizationStatus()async->UNAuthorizationStatus {await center.notificationSettings().authorizationStatus}
    public func requests()throws->[BridgeRequest] {try store().all()}
    public func logs()throws->[BridgeLog] {try store().events()}
    public func recordDiagnostic(_ message:String) {try? store().event(message)}
    public func request(_ id:String)throws->BridgeRequest {
        let s=try store()
        guard let r=try s.get(id),r.sourceApp==s.owner else{throw BridgeFailure.invalidRequest}
        return r
    }
    public func resolve(_ input:String)throws->BridgeRequest {
        let s=try store()
        let raw=input.trimmingCharacters(in:.whitespacesAndNewlines)
        guard !raw.isEmpty else{throw BridgeFailure.invalidInput}
        let exact=raw.hasPrefix(Self.prefix) ? raw : Self.prefix+raw.uppercased()
        if let row=try s.get(exact),row.sourceApp==s.owner{return row}
        let full=try NSRegularExpression(pattern:#"(?im)^Ref:[^\n]*\[(com\.itorah\.shortcuts\.trigger\.[0-9a-f-]{36})\]\s*$"#)
        let fullNS=raw as NSString
        if let m=full.matches(in:raw,range:NSRange(location:0,length:fullNS.length)).last {
            let exactID=fullNS.substring(with:m.range(at:1))
            guard let row=try s.get(exactID),row.sourceApp==s.owner else{throw BridgeFailure.invalidRequest}
            return row
        }
        let regex=try NSRegularExpression(pattern:#"iT-[0-9A-Fa-f]{16}(?![0-9A-Fa-f])"#,options:.caseInsensitive)
        let ns=raw as NSString
        guard let match=regex.matches(in:raw,range:NSRange(location:0,length:ns.length)).last else{throw BridgeFailure.invalidRequest}
        let token=ns.substring(with:match.range).uppercased()
        let rows=try s.all().filter{$0.sourceApp==s.owner && Self.reference($0.id).uppercased()==token}
        guard rows.count==1,let row=rows.first else{throw BridgeFailure.invalidRequest}
        return row
    }
    public func deliveredIDs()async->Set<String> {Set(await center.deliveredNotifications().map{$0.request.identifier}.filter{$0.hasPrefix(Self.prefix)})}
    public func pendingIDs()async->Set<String> {Set(await center.pendingNotificationRequests().map{$0.identifier}.filter{$0.hasPrefix(Self.prefix)})}
    public func submit(_ draft:BridgeSubmission,files:[IntentFile]=[],linkedIdentifier:@Sendable (String)->EntityIdentifier)async throws->BridgeRequest {
        let s=try store()
        guard [.authorized,.provisional,.ephemeral].contains(await authorizationStatus()) else{throw BridgeFailure.permission}
        try draft.payload.validate()
        guard draft.delay.isFinite,draft.delay>=0,draft.delay<=365*86400,draft.expiresAfter.isFinite,draft.expiresAfter>0,draft.expiresAfter<=365*86400,
              draft.action.utf8.count<=1024,draft.title.utf8.count<=1024,draft.subtitle.utf8.count<=1024,draft.body.utf8.count<=8192,
              (draft.agent?.utf8.count ?? 0)<=1024,(draft.avatar?.image?.count ?? 0)<=5*1024*1024 else{throw BridgeFailure.invalidPayload}
        let id=Self.prefix+UUID().uuidString
        let stored=try s.copyFiles(files,id:id,stage:"input")
        var persisted=false
        defer{if !persisted,let url=try? s.requestDirectory(id){try? FileManager.default.removeItem(at:url)}}
        let c=UNMutableNotificationContent()
        c.title=draft.title;c.subtitle=draft.subtitle
        c.body=draft.body
        c.interruptionLevel=draft.delivery == .visible ? .active:.passive
        c.sound=draft.delivery == .visible && draft.sound ? .default:nil
        c.userInfo=["requestID":id,"owner":s.owner,"mode":draft.delivery.rawValue,"protocolVersion":1]
        let associated=linkedIdentifier(id)
        guard associated.identifier==id else{throw BridgeFailure.invalidPayload}
        c.appEntityIdentifiers=[associated]
        s.event("Notification link "+String(reflecting:associated.entityType)+" id="+id)
        var previewDirectory:URL?
        if draft.attachPreview,let ref=stored.first(where:{r in
            guard let t=r.type.flatMap({UTType($0)}) else{return false}
            return (t.conforms(to:.image) && r.bytes<=10*1024*1024)||(t.conforms(to:.audio) && r.bytes<=5*1024*1024)||(t.conforms(to:.movie) && r.bytes<=50*1024*1024)
        }) {
            let tmp=FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString,isDirectory:true)
            previewDirectory=tmp;try FileManager.default.createDirectory(at:tmp,withIntermediateDirectories:true)
            let target=tmp.appendingPathComponent(ref.filename)
            try FileManager.default.copyItem(at:s.fileURL(ref,id:id),to:target)
            c.attachments=[try UNNotificationAttachment(identifier:"preview",url:target)]
        }
        defer{if let previewDirectory{try? FileManager.default.removeItem(at:previewDirectory)}}
        let content:UNNotificationContent
        if let avatar=draft.avatar {
            do {content=try await BridgeCommunication.decorate(c,avatar:avatar,action:draft.action)}
            catch {
                guard draft.allowOrdinaryFallback else{throw error}
                s.event("Avatar fallback \(id): \(error.localizedDescription)")
                content=c
            }
        } else {content=c}
        let interval=draft.delay == 0 ? 0 : max(1,draft.delay)
        let now=Date()
        try draft.shortcutRoute?.validate(payload:draft.payload,files:stored)
        var row=BridgeRequest(id:id,sourceApp:s.owner,protocolVersion:1,action:draft.action,title:draft.title,subtitle:c.subtitle,body:draft.body,agent:draft.agent,delivery:draft.delivery,createdAt:now,dueAt:now.addingTimeInterval(interval),expiresAt:now.addingTimeInterval(interval+draft.expiresAfter),status:"scheduled",cleanup:"pending",payload:draft.payload,files:stored)
        row.shortcutRoute=draft.shortcutRoute
        try s.transaction{try s.put(row)};persisted=true
        do {
            let trigger=interval>0 ? UNTimeIntervalNotificationTrigger(timeInterval:interval,repeats:false):nil
            try await center.add(UNNotificationRequest(identifier:id,content:content,trigger:trigger))
            let actual=try request(id)
            if actual.status=="cancelled" {try await removeNotification(id)}
            s.event("Scheduled \(id) \(draft.delivery.rawValue) files=\(stored.count)")
            return try request(id)
        } catch {
            _=try? s.update(id){if $0.status=="scheduled"{$0.status="send failed";$0.error=error.localizedDescription;$0.finishedAt=Date()}}
            s.event("Send failed \(id)");throw error
        }
    }
    /// Forward your host's UNUserNotificationCenterDelegate callback here for library notifications.
    /// Return nil for unrelated notifications so existing host behavior is preserved.
    public func presentationOptions(for notification:UNNotification)async->UNNotificationPresentationOptions? {
        let id=notification.request.identifier
        guard id.hasPrefix(Self.prefix),let s=try? store(),let row=try? s.update(id,{$0.observedAt=Date()}) else{return nil}
        s.event("Delivered \(id) \(row.delivery.rawValue)")
        if row.cleanup=="removed" || row.status=="cancelled" || row.cleanup=="removing" {return []}
        switch row.delivery {
        case .hiddenForeground:return []
        case .silent:return [.list]
        case .visible:return notification.request.content.sound == nil ? [.list,.banner]:[.list,.banner,.sound]
        }
    }
    public func receive(id:String,remove:Bool=true,shortcutName:String?=nil,shortcutInputKind:BridgeShortcutInputKind?=nil)async throws->BridgeRequest {
        let s=try store()
        let delivered=await deliveredIDs()
        let row=try s.update(id){r in
            guard r.status=="scheduled" else{throw BridgeFailure.duplicate}
            guard r.expiresAt>Date() else{throw BridgeFailure.expired}
            guard delivered.contains(id) || r.observedAt != nil || r.dueAt<=Date().addingTimeInterval(0.15) else{throw BridgeFailure.notDue}
            let route=try BridgeShortcutRoute.resolved(existing:r.shortcutRoute,name:shortcutName,input:shortcutInputKind)
            try route?.validate(payload:r.payload,files:r.files)
            r.shortcutRoute=route
            r.status="acknowledged";r.acknowledgedAt=Date();r.cleanup=remove ? "removing":"kept"
        }
        s.event("Received \(id) remove=\(remove) routing=\(row.shortcutRoute?.input.rawValue ?? "none")")
        if remove {try await removeNotification(id)}
        return remove ? try request(id):row
    }
    public func removeNotification(_ id:String)async throws {
        let s=try store()
        _=try s.update(id){r in
            guard ["acknowledged","completed","failed","cancelled"].contains(r.status) else{throw BridgeFailure.invalidState}
            r.cleanup="removing"
        }
        var absent=0
        for i in 0..<12 {
            center.removeDeliveredNotifications(withIdentifiers:[id]);center.removePendingNotificationRequests(withIdentifiers:[id])
            try await Task.sleep(for:.milliseconds(i<3 ? 120:200))
            let delivered=await deliveredIDs(),pending=await pendingIDs()
            absent = (!delivered.contains(id) && !pending.contains(id)) ? absent+1:0
            if absent>=4 {break}
        }
        let removed=absent>=4
        _=try s.update(id){$0.cleanup=removed ? "removed":"still present"}
        s.event((removed ? "Verified removed ":"Cleanup failed ")+id)
        guard removed else{throw BridgeFailure.cleanup}
    }
    public func complete(id:String,payload:BridgePayload,files:[IntentFile]=[])throws->BridgeRequest {
        let s=try store()
        try payload.validate()
        let previous=try request(id)
        guard previous.status=="acknowledged",["removed","kept"].contains(previous.cleanup) else{throw BridgeFailure.invalidState}
        let stage="result-"+UUID().uuidString
        let refs=try s.copyFiles(files,id:id,stage:stage)
        do {
            let result=try s.update(id){r in
                guard r.status=="acknowledged",["removed","kept"].contains(r.cleanup) else{throw BridgeFailure.invalidState}
                r.status="completed";r.result=payload;r.resultFiles=refs;r.finishedAt=Date()
            }
            s.event("Completed \(id) files=\(refs.count)");return result
        } catch {if let dir=try? s.requestDirectory(id){try? FileManager.default.removeItem(at:dir.appendingPathComponent(stage))};throw error}
    }
    public func fail(id:String,reason:String)throws->BridgeRequest {
        let s=try store()
        let row=try s.update(id){r in
            guard r.status=="acknowledged",["removed","kept"].contains(r.cleanup) else{throw BridgeFailure.invalidState}
            r.status="failed";r.error=String(reason.prefix(4096));r.finishedAt=Date()
        }
        s.event("Failed \(id)");return row
    }
    public func cancel(id:String)async throws->BridgeRequest {
        let s=try store()
        _=try s.update(id){r in
            guard r.status=="scheduled" else{throw BridgeFailure.invalidState}
            r.status="cancelled";r.finishedAt=Date();r.cleanup="removing"
        }
        try await removeNotification(id);return try request(id)
    }
    public func files(id:String,result:Bool=false,kind:UTType?=nil,excludeMedia:Bool=false)throws->[IntentFile] {
        let s=try store(),row=try request(id)
        let all=result ? row.resultFiles:row.files
        let selected=all.filter{r in
            let type=r.type.flatMap{UTType($0)} ?? .data
            if excludeMedia{return !type.conforms(to:.image) && !type.conforms(to:.audio) && !type.conforms(to:.movie)}
            return kind.map{type.conforms(to:$0)} ?? true
        }
        return try s.intentFiles(selected,id:id)
    }
    /// Explicit retention operation. Never prunes an unfinished or still-visible request.
    public func clearOwnedNotifications()async throws->Int {
        let visible=await deliveredIDs(),pending=await pendingIDs()
        let ids=visible.union(pending)
        var count=0
        for row in try requests() where ids.contains(row.id) {
            if row.status=="scheduled" { _=try await cancel(id:row.id) }
            else if ["acknowledged","completed","failed","cancelled"].contains(row.status) { try await removeNotification(row.id) }
            else { continue }
            count+=1
        }
        return count
    }
    public func prune(terminalBefore date:Date)async throws->Int {
        let s=try store(),visible=await deliveredIDs(),pending=await pendingIDs()
        var n=0
        for row in try s.all() where ["completed","failed","cancelled","send failed"].contains(row.status) {
            guard let end=row.finishedAt,end<date,!visible.contains(row.id),!pending.contains(row.id) else{continue}
            try s.transaction {
                guard let current=try s.get(row.id),current.finishedAt==row.finishedAt else{throw BridgeFailure.invalidState}
                try s.delete(row.id)
            }
            if let path=try? s.requestDirectory(row.id){try? FileManager.default.removeItem(at:path)}
            n+=1
        }
        s.event("Pruned \(n) terminal requests");return n
    }
}
@MainActor enum BridgeCommunication {
    static func decorate(_ original:UNMutableNotificationContent,avatar:BridgeAvatar,action:String)async throws->UNNotificationContent {
        let image=avatar.image.map{INImage(imageData:$0)}
        let sender=INPerson(personHandle:INPersonHandle(value:avatar.identifier,type:.unknown),nameComponents:nil,displayName:avatar.name,image:image,contactIdentifier:nil,customIdentifier:avatar.identifier,isMe:false,suggestionType:.none)
        // Work on a copy so an explicitly allowed fallback keeps the ordinary notification intact.
        guard let content=original.mutableCopy() as? UNMutableNotificationContent else{throw BridgeFailure.notification("Notification copy failed")}
        content.appEntityIdentifiers=original.appEntityIdentifiers
        content.attachments=original.attachments
        content.title=avatar.name
        let intent=INSendMessageIntent(recipients:nil,outgoingMessageType:.outgoingMessageText,content:content.body,speakableGroupName:nil,conversationIdentifier:avatar.identifier,serviceName:"iTorah Bridge",sender:sender,attachments:nil)
        if let image{intent.setImage(image,forParameterNamed:\.sender)}
        let interaction=INInteraction(intent:intent,response:nil);interaction.direction = .incoming
        try await interaction.donate()
        let updated=try content.updating(from:intent)
        guard let inspect=updated.mutableCopy() as? UNMutableNotificationContent,
              Set(inspect.appEntityIdentifiers)==Set(original.appEntityIdentifiers),
              inspect.attachments.count==original.attachments.count else {
            throw BridgeFailure.notification("Communication conversion dropped linked entities or attachment")
        }
        guard updated.interruptionLevel==original.interruptionLevel,updated.userInfo["requestID"] as? String==original.userInfo["requestID"] as? String,
              updated.body==original.body else{throw BridgeFailure.notification("Communication notification lost correlation data")}
        return updated
    }
}

