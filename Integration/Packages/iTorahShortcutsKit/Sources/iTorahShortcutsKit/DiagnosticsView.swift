import SwiftUI
import AppIntents
import UserNotifications

/// Optional host UI. It does not introduce any additional App Intents.
public struct BridgeDiagnosticsView:View {
    @State private var rows:[BridgeRequest]=[]
    @State private var events:[BridgeLog]=[]
    @State private var permission:UNAuthorizationStatus = .notDetermined
    @State private var error:String?
    public init(){}
    public var body:some View {
        List {
            Section {
                LabeledContent(String(localized:"Notifications",bundle:.module),value:permission == .authorized ? String(localized:"Authorized",bundle:.module):String(describing:permission))
                Button(String(localized:"Allow notifications",bundle:.module)) {
                    Task {do{_=try await iTorahBridge.shared.requestAuthorization();await refresh()}catch{self.error=error.localizedDescription}}
                }
                if let error {Text(error).foregroundStyle(.red)}
            }
            Section(String(localized:"Requests",bundle:.module)) {
                Button(String(localized:"Clear owned test notifications",bundle:.module),role:.destructive) {
                    Task {do{_=try await iTorahBridge.shared.clearOwnedNotifications();await refresh()}catch{self.error=error.localizedDescription}}
                }
                ForEach(rows) {row in
                    VStack(alignment:.leading,spacing:6){
                        HStack{Text(row.action).font(.headline);Spacer();Text(Bundle.module.localizedString(forKey:row.status,value:row.status,table:nil)).font(.caption.weight(.semibold)).foregroundStyle(row.status=="completed" ? .green:.secondary)}
                        Text(iTorahBridge.reference(row.id)).font(.caption.monospaced()).textSelection(.enabled)
                        Text(row.createdAt,style:.time).font(.caption).foregroundStyle(.secondary)
                        Text(String(localized:"Cleanup",bundle:.module)+": "+Bundle.module.localizedString(forKey:row.cleanup,value:row.cleanup,table:nil)).font(.caption).foregroundStyle(row.cleanup=="removed" ? .green:.secondary)
                        if let text=row.result?.text{Text(text)}
                        if let reason=row.error{Text(reason).foregroundStyle(.red)}
                        ForEach(row.resultFiles){file in
                            Label(file.filename+" · "+ByteCountFormatter.string(fromByteCount:file.bytes,countStyle:.file),systemImage:"doc").font(.caption)
                        }
                    }.padding(.vertical,4)
                }
            }
            Section(String(localized:"Event log",bundle:.module)) {
                ForEach(events.prefix(35)){event in
                    VStack(alignment:.leading){Text(event.message).font(.caption.monospaced()).textSelection(.enabled);Text(event.date,style:.time).font(.caption2).foregroundStyle(.secondary)}
                }
            }
            Section(String(localized:"Setup",bundle:.module)){
                Text(String(localized:"Create a notification automation for this app. Add iTorah Bridge in Receive request mode, select Associated Content, and use the returned entity properties. Add the same action in Return result mode to send results back.",bundle:.module))
                    .font(.footnote)
            }
        }
        .refreshable{await refresh()}
        .task{while !Task.isCancelled{await refresh();try? await Task.sleep(for:.seconds(1))}}
    }
    @MainActor private func refresh()async {
        do{rows=try await iTorahBridge.shared.requests();events=try await iTorahBridge.shared.logs();permission=await iTorahBridge.shared.authorizationStatus();error=nil}catch{self.error=error.localizedDescription}
    }
}

