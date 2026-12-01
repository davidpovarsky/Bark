import Foundation
import SQLite3
import AppIntents
import CryptoKit
import UniformTypeIdentifiers

final class BridgeStore {
    let owner:String
    let root:URL
    let config:BridgeConfiguration
    private let db:OpaquePointer
    private let transient=unsafeBitCast(-1,to:sqlite3_destructor_type.self)
    init(config:BridgeConfiguration = .host)throws {
        self.config=config
        owner=Bundle.main.bundleIdentifier ?? "iTorahHost"
        let base:URL
        if let group=config.appGroup {
            guard let url=FileManager.default.containerURL(forSecurityApplicationGroupIdentifier:group) else {throw BridgeFailure.unavailableStorage}
            base=url
        } else {base=try FileManager.default.url(for:.applicationSupportDirectory,in:.userDomainMask,appropriateFor:nil,create:true)}
        root=base.appendingPathComponent("iTorahShortcutsKit",isDirectory:true).appendingPathComponent(owner,isDirectory:true)
        try FileManager.default.createDirectory(at:root,withIntermediateDirectories:true)
        var ptr:OpaquePointer?
        guard sqlite3_open_v2(root.appendingPathComponent("requests.sqlite3").path,&ptr,SQLITE_OPEN_CREATE|SQLITE_OPEN_READWRITE|SQLITE_OPEN_FULLMUTEX,nil)==SQLITE_OK,let connection=ptr else {if let ptr{sqlite3_close(ptr)};throw BridgeFailure.unavailableStorage}
        db=connection
        sqlite3_busy_timeout(db,5000)
        do {
            try sql("PRAGMA journal_mode=WAL")
            try sql("PRAGMA synchronous=FULL")
            try sql("CREATE TABLE IF NOT EXISTS requests (id TEXT PRIMARY KEY NOT NULL, created REAL NOT NULL, data BLOB NOT NULL)")
            try sql("CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY AUTOINCREMENT, data BLOB NOT NULL)")
        } catch {sqlite3_close(db);throw error}
    }
    deinit {sqlite3_close(db)}
    func error()->BridgeFailure { .sqlite(String(cString:sqlite3_errmsg(db))) }
    func sql(_ q:String)throws {
        guard sqlite3_exec(db,q,nil,nil,nil)==SQLITE_OK else {throw error()}
    }
    func transaction<T>(_ body:()throws->T)throws->T {
        try sql("BEGIN IMMEDIATE")
        do {let value=try body();try sql("COMMIT");return value}
        catch {try? sql("ROLLBACK");throw error}
    }
    func statement<T>(_ q:String,_ body:(OpaquePointer)throws->T)throws->T {
        var s:OpaquePointer?
        guard sqlite3_prepare_v2(db,q,-1,&s,nil)==SQLITE_OK,let s else {throw error()}
        defer{sqlite3_finalize(s)}
        return try body(s)
    }
    func bind(_ s:OpaquePointer,_ i:Int32,_ value:String)throws {
        guard sqlite3_bind_text(s,i,value,-1,transient)==SQLITE_OK else{throw error()}
    }
    func bind(_ s:OpaquePointer,_ i:Int32,_ data:Data)throws {
        let result=data.withUnsafeBytes{sqlite3_bind_blob(s,i,$0.baseAddress,Int32($0.count),transient)}
        guard result==SQLITE_OK else{throw error()}
    }
    func decode<T:Decodable>(_ s:OpaquePointer,_ type:T.Type,_ i:Int32=0)throws->T {
        let count=Int(sqlite3_column_bytes(s,i))
        guard let bytes=sqlite3_column_blob(s,i),count>0 else{throw BridgeFailure.unavailableStorage}
        return try JSONDecoder().decode(type,from:Data(bytes:bytes,count:count))
    }
    func step(_ s:OpaquePointer)throws {guard sqlite3_step(s)==SQLITE_DONE else{throw error()}}
    func get(_ id:String)throws->BridgeRequest? {
        try statement("SELECT data FROM requests WHERE id=?"){s in
            try bind(s,1,id)
            switch sqlite3_step(s){case SQLITE_ROW:return try decode(s,BridgeRequest.self);case SQLITE_DONE:return nil;default:throw error()}
        }
    }
    func all()throws->[BridgeRequest] {
        try statement("SELECT data FROM requests ORDER BY created DESC"){s in
            var rows:[BridgeRequest]=[]
            while true {switch sqlite3_step(s){case SQLITE_ROW:rows.append(try decode(s,BridgeRequest.self));case SQLITE_DONE:return rows;default:throw error()}}
        }
    }
    func put(_ row:BridgeRequest)throws {
        guard row.sourceApp==owner else{throw BridgeFailure.invalidRequest}
        let data=try JSONEncoder().encode(row)
        try statement("INSERT INTO requests(id,created,data) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data"){s in
            try bind(s,1,row.id);sqlite3_bind_double(s,2,row.createdAt.timeIntervalSince1970);try bind(s,3,data);try step(s)
        }
    }
    func update(_ id:String,_ block:(inout BridgeRequest)throws->Void)throws->BridgeRequest {
        try transaction {
            guard var row=try get(id),row.sourceApp==owner else{throw BridgeFailure.invalidRequest}
            try block(&row);try put(row);return row
        }
    }
    func delete(_ id:String)throws {try statement("DELETE FROM requests WHERE id=?"){s in try bind(s,1,id);try step(s)}}
    func event(_ message:String) {
        do {
            try statement("INSERT INTO events(data) VALUES(?)"){s in try bind(s,1,JSONEncoder().encode(BridgeLog(message:message)));try step(s)}
            try sql("DELETE FROM events WHERE seq NOT IN (SELECT seq FROM events ORDER BY seq DESC LIMIT 500)")
        } catch {NSLog("iTorah Bridge log failed: %@",error.localizedDescription)}
    }
    func events()throws->[BridgeLog] {
        try statement("SELECT data FROM events ORDER BY seq DESC"){s in
            var rows:[BridgeLog]=[]
            while true{switch sqlite3_step(s){case SQLITE_ROW:rows.append(try decode(s,BridgeLog.self));case SQLITE_DONE:return rows;default:throw error()}}
        }
    }
    func requestDirectory(_ id:String)throws->URL {
        guard id.hasPrefix(iTorahBridge.prefix),UUID(uuidString:String(id.dropFirst(iTorahBridge.prefix.count))) != nil else{throw BridgeFailure.invalidRequest}
        return root.appendingPathComponent("files",isDirectory:true).appendingPathComponent(id,isDirectory:true)
    }
    func copyFiles(_ input:[IntentFile],id:String,stage:String)throws->[BridgeFile] {
        guard input.count<=config.maximumFiles,config.maximumFileBytes>0 else{throw BridgeFailure.fileLimit}
        let dir=try requestDirectory(id).appendingPathComponent(stage,isDirectory:true)
        try FileManager.default.createDirectory(at:dir,withIntermediateDirectories:true)
        var total:Int64=0
        var refs:[BridgeFile]=[]
        do {
            for f in input {
                let uuid=UUID().uuidString
                let filename=URL(fileURLWithPath:f.filename).lastPathComponent
                let safe=filename.isEmpty || filename=="." || filename==".." ? "file" : String(filename.prefix(200))
                let folder=dir.appendingPathComponent(uuid,isDirectory:true)
                try FileManager.default.createDirectory(at:folder,withIntermediateDirectories:true)
                let target=folder.appendingPathComponent(safe)
                var count:Int64=0
                var sha=SHA256()
                if let source=f.fileURL {
                    let access=source.startAccessingSecurityScopedResource();defer{if access{source.stopAccessingSecurityScopedResource()}}
                    guard (try source.resourceValues(forKeys:[.isRegularFileKey])).isRegularFile==true else{throw BridgeFailure.corruptFile}
                    FileManager.default.createFile(atPath:target.path,contents:nil)
                    let reader=try FileHandle(forReadingFrom:source),writer=try FileHandle(forWritingTo:target)
                    defer{try? reader.close();try? writer.close()}
                    while let data=try reader.read(upToCount:256*1024),!data.isEmpty {
                        count+=Int64(data.count);guard total+count<=config.maximumFileBytes else{throw BridgeFailure.fileLimit}
                        sha.update(data:data);try writer.write(contentsOf:data)
                    }
                    try writer.synchronize()
                } else {
                    let data=f.data;count=Int64(data.count)
                    guard total+count<=config.maximumFileBytes else{throw BridgeFailure.fileLimit}
                    sha.update(data:data);try data.write(to:target,options:.atomic)
                }
                total+=count
                refs.append(.init(id:uuid,filename:safe,type:(f.type ?? UTType(filenameExtension:(safe as NSString).pathExtension))?.identifier,bytes:count,sha256:sha.finalize().map{String(format:"%02x",$0)}.joined(),relativePath:stage+"/"+uuid+"/"+safe))
            }
            return refs
        } catch {try? FileManager.default.removeItem(at:dir);throw error}
    }
    func fileURL(_ file:BridgeFile,id:String)throws->URL {
        let base=try requestDirectory(id).standardizedFileURL
        let url=base.appendingPathComponent(file.relativePath).standardizedFileURL
        guard url.path.hasPrefix(base.path+"/"),url.resolvingSymlinksInPath().path.hasPrefix(base.resolvingSymlinksInPath().path+"/") else{throw BridgeFailure.corruptFile}
        let handle=try FileHandle(forReadingFrom:url);defer{try? handle.close()}
        var digest=SHA256();var n:Int64=0
        while let data=try handle.read(upToCount:256*1024),!data.isEmpty {digest.update(data:data);n+=Int64(data.count)}
        guard n==file.bytes,digest.finalize().map({String(format:"%02x",$0)}).joined()==file.sha256 else{throw BridgeFailure.corruptFile}
        return url
    }
    func intentFiles(_ refs:[BridgeFile],id:String)throws->[IntentFile] {
        try refs.map{ref in
            var result=IntentFile(fileURL:try fileURL(ref,id:id),filename:ref.filename,type:ref.type.flatMap{UTType($0)})
            result.removedOnCompletion=false
            return result
        }
    }
}

