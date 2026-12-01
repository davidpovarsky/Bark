import Foundation
import AppIntents
import GeoToolbox
import UniformTypeIdentifiers
import CoreLocation

public enum BridgeDelivery: String, Codable, AppEnum, CaseIterable, Sendable {
    case silent, visible, hiddenForeground
    public static let typeDisplayRepresentation: TypeDisplayRepresentation = "Delivery"
    public static let caseDisplayRepresentations: [Self:DisplayRepresentation] = [
        .silent:"Silent", .visible:"Visible", .hiddenForeground:"Hidden in foreground (experimental)"
    ]
}
public enum BridgeOperation: String, AppEnum, CaseIterable, Sendable {
    case receive, read, complete, send, fail, cancel, remove
    public static let typeDisplayRepresentation: TypeDisplayRepresentation = "Bridge operation"
    public static let caseDisplayRepresentations: [Self:DisplayRepresentation] = [
        .receive:"Receive request", .read:"Read request", .complete:"Return result", .send:"Send request",
        .fail:"Report failure", .cancel:"Cancel scheduled request", .remove:"Remove notification"
    ]
}

public enum BridgeShortcutInputKind: String, Codable, AppEnum, CaseIterable, Sendable {
    case request, none, text, richText, json, integer, decimal, boolean, date, duration, urls, contacts, locations, files, images, documents, audio, video, objects, tasks, events, nestedObjects
    public static let typeDisplayRepresentation:TypeDisplayRepresentation = "Shortcut input type"
    public static let caseDisplayRepresentations:[Self:DisplayRepresentation] = [
        .request:"Entire request", .none:"No input", .text:"Text", .richText:"Rich text", .json:"JSON", .integer:"Integer", .decimal:"Decimal", .boolean:"Boolean", .date:"Date", .duration:"Duration", .urls:"URLs", .contacts:"Contacts", .locations:"Locations", .files:"All files", .images:"Images", .documents:"Documents", .audio:"Audio", .video:"Video", .objects:"Objects", .tasks:"Tasks", .events:"Events", .nestedObjects:"Nested objects"
    ]
    public var label: String {
        switch self {
            case .request: String(localized:"Entire request",bundle:.module)
            case .none: String(localized:"No input",bundle:.module)
            case .text: String(localized:"Text",bundle:.module)
            case .richText: String(localized:"Rich text",bundle:.module)
            case .json: String(localized:"JSON",bundle:.module)
            case .integer: String(localized:"Integer",bundle:.module)
            case .decimal: String(localized:"Decimal",bundle:.module)
            case .boolean: String(localized:"Boolean",bundle:.module)
            case .date: String(localized:"Date",bundle:.module)
            case .duration: String(localized:"Duration",bundle:.module)
            case .urls: String(localized:"URLs",bundle:.module)
            case .contacts: String(localized:"Contacts",bundle:.module)
            case .locations: String(localized:"Locations",bundle:.module)
            case .files: String(localized:"All files",bundle:.module)
            case .images: String(localized:"Images",bundle:.module)
            case .documents: String(localized:"Documents",bundle:.module)
            case .audio: String(localized:"Audio",bundle:.module)
            case .video: String(localized:"Video",bundle:.module)
            case .objects: String(localized:"Objects",bundle:.module)
            case .tasks: String(localized:"Tasks",bundle:.module)
            case .events: String(localized:"Events",bundle:.module)
            case .nestedObjects: String(localized:"Nested objects",bundle:.module)
        }
    }
}
public struct BridgeShortcutRoute: Codable, Sendable, Equatable {
    public let name:String
    public let input:BridgeShortcutInputKind
    public init(name:String,input:BridgeShortcutInputKind = .request) {
        self.name=name;self.input=input
    }
    public func validate(payload:BridgePayload,files:[BridgeFile])throws {
        guard !name.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty, name.utf8.count<=512,
              !name.unicodeScalars.contains(where:{CharacterSet.controlCharacters.contains($0)}) else{throw BridgeFailure.invalidRoute}
        let valid:Bool
        let types=files.map{$0.type.flatMap{UTType($0)} ?? .data}
        switch input {
        case .request,.none:valid=true
        case .text:valid=payload.text != nil
        case .richText:valid=payload.richText != nil
        case .json:valid=payload.json != nil
        case .integer:valid=payload.integer != nil
        case .decimal:valid=payload.decimal != nil
        case .boolean:valid=payload.boolean != nil
        case .date:valid=payload.date != nil
        case .duration:valid=payload.durationSeconds != nil
        case .urls:valid = !payload.urls.isEmpty
        case .contacts:valid = !payload.contacts.isEmpty
        case .locations:valid = !payload.locations.isEmpty
        case .files:valid = !files.isEmpty
        case .images:valid=types.contains{$0.conforms(to:.image)}
        case .documents:valid=types.contains{!$0.conforms(to:.image) && !$0.conforms(to:.audio) && !$0.conforms(to:.movie)}
        case .audio:valid=types.contains{$0.conforms(to:.audio)}
        case .video:valid=types.contains{$0.conforms(to:.movie)}
        case .objects:valid = !payload.objects.isEmpty
        case .tasks:valid=payload.objects.contains{$0.kind=="task"}
        case .events:valid=payload.objects.contains{$0.kind=="event"}
        case .nestedObjects:valid=payload.objects.contains{$0.parentID != nil}
        }
        guard valid else{throw BridgeFailure.invalidRouteInput}
    }
    public static func resolved(existing:Self?,name:String?,input:BridgeShortcutInputKind?)throws->Self? {
        let target = name.flatMap{$0.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty ? nil:$0} ?? existing?.name
        guard let target else {
            if input != nil {throw BridgeFailure.invalidRoute}
            return nil
        }
        return .init(name:target,input:input ?? existing?.input ?? .request)
    }
}


public struct BridgeObject: Codable, Sendable, Identifiable {
    public var id:String
    public var kind:String
    public var title:String
    public var notes:String
    public var parentID:String?
    public var json:String?
    public var due:Date?
    public var end:Date?
    public var email:String?
    public var latitude:Double?
    public var longitude:Double?
    public var completed:Bool?
    public init(id:String=UUID().uuidString,kind:String,title:String,notes:String="",parentID:String?=nil,json:String?=nil,due:Date?=nil,end:Date?=nil,email:String?=nil,latitude:Double?=nil,longitude:Double?=nil,completed:Bool?=nil) {
        self.id=id;self.kind=kind;self.title=title;self.notes=notes;self.parentID=parentID;self.json=json;self.due=due;self.end=end;self.email=email;self.latitude=latitude;self.longitude=longitude;self.completed=completed
    }
}
/// A persistent, app-independent data envelope. Actual files are supplied separately.
public struct BridgePayload: Codable, Sendable {
    public var text:String?
    public var richText:AttributedString?
    public var json:String?
    public var integer:Int?
    public var decimal:Double?
    public var boolean:Bool?
    public var date:Date?
    public var durationSeconds:Double?
    public var urls:[URL]=[]
    public var contacts:[IntentPerson]=[]
    public var locations:[PlaceDescriptor]=[]
    public var objects:[BridgeObject]=[]
    public init() {}
    public static func formatted(_ markdown:String)throws->AttributedString {
        try AttributedString(markdown:markdown,options:.init(interpretedSyntax:.inlineOnlyPreservingWhitespace))
    }
    public func validate()throws {
        if let json { _=try JSONSerialization.jsonObject(with:Data(json.utf8),options:[.fragmentsAllowed]) }
        if let n=decimal,!n.isFinite {throw BridgeFailure.invalidPayload}
        if let n=durationSeconds,(!n.isFinite || abs(n)>1e12) {throw BridgeFailure.invalidPayload}
        let ids=Set(objects.map(\.id))
        guard ids.count==objects.count,objects.count<=10_000,
              objects.allSatisfy({ !$0.id.isEmpty && $0.id.count<=200 && !$0.id.contains("#") && ($0.parentID == nil || ids.contains($0.parentID!)) }) else {throw BridgeFailure.invalidPayload}
        let parents=Dictionary(uniqueKeysWithValues:objects.map{($0.id,$0.parentID)})
        for object in objects {
            var seen=Set([object.id]);var cursor=object.parentID
            while let next=cursor {
                guard seen.insert(next).inserted else {throw BridgeFailure.invalidPayload}
                cursor=parents[next] ?? nil
            }
            if let value=object.json { _=try JSONSerialization.jsonObject(with:Data(value.utf8),options:[.fragmentsAllowed]) }
        }
        guard try JSONEncoder().encode(self).count<=8*1024*1024 else {throw BridgeFailure.invalidPayload}
    }
}
public struct BridgeAvatar: Sendable {
    public var name:String
    public var identifier:String
    public var image:Data?
    public init(name:String,identifier:String,image:Data?=nil) {self.name=name;self.identifier=identifier;self.image=image}
}
public struct BridgeSubmission: Sendable {
    public var action:String
    public var title:String
    public var subtitle:String
    public var body:String
    public var agent:String?
    public var delivery:BridgeDelivery
    public var sound:Bool
    public var delay:TimeInterval
    public var expiresAfter:TimeInterval
    public var avatar:BridgeAvatar?
    public var allowOrdinaryFallback:Bool
    public var shortcutRoute:BridgeShortcutRoute?
    public var attachPreview:Bool
    public var payload:BridgePayload
    public init(action:String,title:String="iTorah Bridge",subtitle:String="",body:String="",agent:String?=nil,delivery:BridgeDelivery = .silent,sound:Bool=false,delay:TimeInterval=1,expiresAfter:TimeInterval=7*86400,avatar:BridgeAvatar?=nil,allowOrdinaryFallback:Bool=false,shortcutRoute:BridgeShortcutRoute?=nil,attachPreview:Bool=false,payload:BridgePayload=BridgePayload()) {
        self.action=action;self.title=title;self.subtitle=subtitle;self.body=body;self.agent=agent;self.delivery=delivery;self.sound=sound;self.delay=delay;self.expiresAfter=expiresAfter;self.avatar=avatar;self.allowOrdinaryFallback=allowOrdinaryFallback;self.shortcutRoute=shortcutRoute;self.attachPreview=attachPreview;self.payload=payload
    }
}
public struct BridgeFile:Codable,Sendable,Identifiable {
    public let id:String
    public let filename:String
    public let type:String?
    public let bytes:Int64
    public let sha256:String
    public let relativePath:String
}
public struct BridgeRequest:Codable,Sendable,Identifiable {
    public let id:String
    public let sourceApp:String
    public let protocolVersion:Int
    public let action:String
    public let title:String
    public let subtitle:String
    public let body:String
    public let agent:String?
    public let delivery:BridgeDelivery
    public let createdAt:Date
    public let dueAt:Date
    public let expiresAt:Date
    public var status:String
    public var cleanup:String
    public var acknowledgedAt:Date?
    public var observedAt:Date?
    public var finishedAt:Date?
    public var error:String?
    public let payload:BridgePayload
    public let files:[BridgeFile]
    public var shortcutRoute:BridgeShortcutRoute? = nil
    public var result:BridgePayload?
    public var resultFiles:[BridgeFile]=[]
}
public struct BridgeLog:Codable,Sendable,Identifiable {
    public var id=UUID()
    public var date=Date()
    public var message:String
}
public enum BridgeFailure:LocalizedError {
    case unavailableStorage, invalidPayload, invalidRequest, notDue, expired, duplicate, invalidState, permission, cleanup, fileLimit, corruptFile, invalidInput, missingLinkedContent, invalidRoute, invalidRouteInput, sqlite(String), notification(String)
    public var errorDescription:String? {
        switch self {
        case .unavailableStorage:String(localized:"iTorah Bridge storage is unavailable.",bundle:.module)
        case .invalidPayload:String(localized:"Invalid or oversized payload.",bundle:.module)
        case .invalidRequest:String(localized:"No matching request in this app.",bundle:.module)
        case .notDue:String(localized:"The request is not due yet.",bundle:.module)
        case .expired:String(localized:"The request has expired.",bundle:.module)
        case .duplicate:String(localized:"The request has already been received.",bundle:.module)
        case .invalidState:String(localized:"The request is not in the required state.",bundle:.module)
        case .permission:String(localized:"Allow notifications in Settings first.",bundle:.module)
        case .cleanup:String(localized:"The system still reports the notification; retry Remove notification.",bundle:.module)
        case .fileLimit:String(localized:"The configured file or byte limit was exceeded.",bundle:.module)
        case .corruptFile:String(localized:"A stored file is missing or failed its integrity check.",bundle:.module)
        case .invalidInput:String(localized:"Select an exact request, or provide its notification body or ID.",bundle:.module)
        case .missingLinkedContent:String(localized:"No linked request was delivered to this action. No notification was removed.",bundle:.module)
        case .invalidRoute:String(localized:"Invalid shortcut target. Supply a nonempty shortcut name.",bundle:.module)
        case .invalidRouteInput:String(localized:"The requested shortcut input is not present in this request.",bundle:.module)
        case .sqlite(let s):"SQLite: "+s
        case .notification(let s):s
        }
    }
}
public struct BridgeConfiguration:Sendable {
    public var appGroup:String?
    public var maximumFileBytes:Int64
    public var maximumFiles:Int
    public init(appGroup:String?=nil,maximumFileBytes:Int64=128*1024*1024,maximumFiles:Int=64) {
        self.appGroup=appGroup;self.maximumFileBytes=maximumFileBytes;self.maximumFiles=maximumFiles
    }
    public static var host:Self {
        let info=Bundle.main.infoDictionary ?? [:]
        return .init(appGroup:info["iTorahShortcutsAppGroup"] as? String,maximumFileBytes:(info["iTorahShortcutsMaxFileBytes"] as? NSNumber)?.int64Value ?? 128*1024*1024,maximumFiles:(info["iTorahShortcutsMaxFiles"] as? NSNumber)?.intValue ?? 64)
    }
}

