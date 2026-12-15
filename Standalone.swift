import SwiftUI

@main
@MainActor
struct PgyCaptureApp: App {
    @StateObject private var model = CaptureModel()

    var body: some Scene {
        Window("蒲公英博主采集器 V2.1", id: "capture") {
            CaptureWindow(model: model)
                .frame(minWidth: 1000, minHeight: 660)
        }
        .defaultSize(width: 1330, height: 840)
    }
}
