import AppKit
import SwiftUI
import WebKit
import UniformTypeIdentifiers

@main
@MainActor
final class StudioApp: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKScriptMessageHandlerWithReply {
    private var window: NSWindow!
    private var web: WKWebView!
    private var root = Services.workspace
    private var capture: NSWindow?
    private var model: CaptureModel?
    private var importing = false
    private var closeApproved = false
    private let page = Bundle.main.url(forResource: "index", withExtension: "html")!

    static func main() {
        let app = NSApplication.shared
        let delegate = StudioApp()
        app.delegate = delegate
        #if UITEST
        app.setActivationPolicy(.prohibited)
        #else
        app.setActivationPolicy(.regular)
        #endif
        withExtendedLifetime(delegate) { app.run() }
    }

    func applicationDidFinishLaunching(_ notice: Notification) {
        let config = WKWebViewConfiguration()
        #if UITEST
        config.userContentController.addUserScript(WKUserScript(source: "window.__testStudio = true", injectionTime: .atDocumentStart, forMainFrameOnly: true))
        #endif
        config.websiteDataStore = .nonPersistent()
        config.userContentController.addScriptMessageHandler(self, contentWorld: .page, name: "studio")
        web = WKWebView(frame: .init(x: 0, y: 0, width: 1340, height: 816), configuration: config)
        web.navigationDelegate = self
        web.allowsLinkPreview = false
        window = NSWindow(contentRect: web.frame, styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = "编导工作台"
        window.delegate = self
        window.isReleasedWhenClosed = false
        window.contentMinSize = NSSize(width: 1000, height: 600)
        window.contentView = web
        window.center()
        #if UITEST
        root = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
        Task { @MainActor in
            try? await Task.sleep(nanoseconds: 55_000_000_000)
            fputs("工作台测试超时\n", stderr)
            exit(4)
        }
        #else
        makeMenus()
        window.setFrameAutosaveName("BiandaoStudio")
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        #endif
        web.loadFileURL(page, allowingReadAccessTo: page.deletingLastPathComponent())
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        #if UITEST
        Task { @MainActor in await StudioTest.run(web, root: root) }
        #endif
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        let url = action.request.url
        if url?.standardizedFileURL == page.standardizedFileURL && action.targetFrame?.isMainFrame == true {
            decisionHandler(.allow)
        } else {
            if action.navigationType == .linkActivated, let url,
               url.absoluteString.range(of: "^https://www\\.xiaohongshu\\.com/explore/[0-9a-fA-F]{24}$",
                                        options: .regularExpression) != nil {
                NSWorkspace.shared.open(url)
            }
            decisionHandler(.cancel)
        }
    }

    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage,
                               replyHandler: @escaping (Any?, String?) -> Void) {
        guard message.frameInfo.isMainFrame, message.webView === web,
              web.url?.standardizedFileURL == page.standardizedFileURL,
              let body = message.body as? Object, let action = body["action"] as? String else {
            replyHandler(nil, "只允许本地工作台操作。")
            return
        }
        let payload = body["payload"] as? Object ?? [:]
        Task { @MainActor in
            do {
                let result: Any
                switch action {
                case "copy":
                    guard let text = payload["text"] as? String, !text.isEmpty else { throw StudioError("没有可复制的文字。") }
                    NSPasteboard.general.clearContents()
                    guard NSPasteboard.general.setString(text, forType: .string) else { throw StudioError("无法写入剪贴板。") }
                    result = true
                case "codex":
                    guard let appURL = NSWorkspace.shared.urlForApplication(withBundleIdentifier: "com.openai.codex") else {
                        throw StudioError("指令已复制，请切换到 Codex 粘贴。")
                    }
                    _ = try await NSWorkspace.shared.openApplication(at: appURL, configuration: .init())
                    result = true
                case "manual", "reveal":
                    guard let name = payload["name"] as? String, let file = Services.skills()[name] else {
                        throw StudioError("未找到本机技能说明，请刷新工作台。")
                    }
                    if action == "reveal" {
                        NSWorkspace.shared.activateFileViewerSelecting([file])
                        result = true
                    } else {
                        result = try String(contentsOf: file, encoding: .utf8)
                    }
                case "collector":
                    openCollector()
                    result = true
                case "xlsx":
                    pickWorkbook()
                    result = true
                case "folder":
                    if !Services.files.fileExists(atPath: root.path) {
                        try Services.files.createDirectory(at: root, withIntermediateDirectories: true)
                    }
                    result = NSWorkspace.shared.open(root)
                case "choose":
                    chooseRoot()
                    result = true
                default:
                    result = try await Services.store(action, payload: payload, root: root)
                }
                replyHandler(result, nil)
            } catch { replyHandler(nil, error.localizedDescription) }
        }
    }

    @objc private func openCollector() {
        if capture == nil {
            let model = CaptureModel()
            let panel = NSWindow(contentRect: .init(x: 0, y: 0, width: 1320, height: 805),
                                 styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
            panel.isReleasedWhenClosed = false
            panel.title = "蒲公英博主采集器  ·  编导工作台"
            panel.contentMinSize = .init(width: 1030, height: 665)
            let content = CaptureWindow(model: model) { [weak self] entries in
                self?.importData(records: entries)
            }
            panel.contentView = NSHostingView(rootView: content)
            panel.center()
            self.model = model
            self.capture = panel
        }
        capture?.makeKeyAndOrderFront(nil)
    }

    @objc private func pickWorkbook() {
        guard !importing else { return }
        let panel = NSOpenPanel()
        panel.title = "选择蒲公英采集器导出的 Excel"
        panel.allowedContentTypes = [UTType(filenameExtension: "xlsx") ?? .data]
        panel.prompt = "预览匹配"
        if panel.runModal() == .OK, let file = panel.url { importData(file: file) }
    }

    private func importData(file: URL? = nil, records: [CreatorCapture] = []) {
        guard !importing else { alert("请先完成当前批次的预览。"); return }
        importing = true
        let folder = Services.files.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let xlsx = folder.appendingPathComponent("preview.xlsx")
        let source = root
        Task { @MainActor in
            defer {
                try? Services.files.removeItem(at: folder)
                importing = false
            }
            do {
                try Services.files.createDirectory(at: folder, withIntermediateDirectories: false,
                                                   attributes: [.posixPermissions: 0o700])
                if let file { try Services.files.copyItem(at: file, to: xlsx) }
                else { try await Task.detached { try CaptureWorkbook.write(records, to: xlsx, summary: []) }.value }
                let args = [xlsx.path, "--root", source.path]
                let stats = try await Services.python("pgy_import", args: args)
                let counts = (stats["按博主"] as? [Object]) ?? []
                let conflicts = counts.reduce(0) { $0 + ($1["冲突行"] as? Int ?? 0) }
                let labels = ["原表外溢", "外溢进店量", "外溢进店人数"].map { key in
                    let total = counts.reduce(0) { $0 + (($1["有数值的行数"] as? [String:Int])?[key] ?? 0) }
                    return "\(key) \(total) 条"
                }
                let prompt = NSAlert()
                prompt.messageText = "将 \(stats["快照数"] ?? 0) 份快照加入商业数据？"
                prompt.informativeText = """
                共 \(stats["笔记记录"] ?? 0) 条记录，已关联案例 \(stats["已配案例"] ?? 0) 条，其中有外溢 \(stats["已配外溢"] ?? 0) 条。身份冲突 \(conflicts) 条。
                \(labels.joined(separator: "，"))。

                新快照保存到本机，已有快照只补缺失的笔记链接。不会修改源表或自动写入飞书。
                目标目录  \(source.path)
                """
                prompt.addButton(withTitle: "追加到本机")
                prompt.addButton(withTitle: "取消").keyEquivalent = "\u{1b}"
                guard prompt.runModal() == .alertFirstButtonReturn else { return }
                let result = try await Services.python("pgy_import", args: args + ["--append"])
                window.makeKeyAndOrderFront(nil)
                let count = result["本地新增快照"] as? Int ?? 0
                let added = result["本地补链条数"] as? Int ?? 0
                _ = try? await web.evaluateJavaScript("studio.refresh('metrics', '新增 \(count) 份快照，已有快照补齐 \(added) 条笔记链接'); void 0")
            } catch { alert("未能完成入库", error.localizedDescription) }
        }
    }

    private func alert(_ title: String, _ info: String = "") {
        let panel = NSAlert()
        panel.messageText = title
        panel.informativeText = info
        panel.runModal()
    }

    @objc private func chooseRoot() {
        guard !importing else { return }
        let panel = NSOpenPanel()
        panel.title = "选择包含「outputs」或「交付」的知识库根目录，也可以选空文件夹"
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.canCreateDirectories = true
        panel.directoryURL = root
        if panel.runModal() == .OK, let folder = panel.url {
            root = folder.resolvingSymlinksInPath()
            UserDefaults.standard.set(root.path, forKey: "libraryRoot")
            web.evaluateJavaScript("location.reload()")
        }
    }

    private func makeMenus() {
        let bar = NSMenu()
        func menu(_ title: String) -> NSMenu {
            let item = bar.addItem(withTitle: title, action: nil, keyEquivalent: "")
            let sub = NSMenu(title: title)
            item.submenu = sub
            return sub
        }
        let system = menu("编导工作台")
        system.addItem(withTitle: "关于编导工作台", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        system.addItem(withTitle: "隐藏编导工作台", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        system.addItem(withTitle: "退出编导工作台", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let file = menu("文件")
        file.addItem(withTitle: "新建脚本", action: #selector(newScript), keyEquivalent: "n").target = self
        file.addItem(withTitle: "保存脚本新版本", action: #selector(save), keyEquivalent: "s").target = self
        file.addItem(withTitle: "打开蒲公英采集器", action: #selector(openCollector), keyEquivalent: "g").target = self
        file.addItem(withTitle: "导入蒲公英 Excel…", action: #selector(pickWorkbook), keyEquivalent: "o").target = self
        file.addItem(withTitle: "关闭窗口", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        let edit = menu("编辑")
        for (name, action, key) in [("撤销","undo:","z"),("重做","redo:","Z"),("剪切","cut:","x"),
                                     ("复制","copy:","c"),("粘贴","paste:","v"),("全选","selectAll:","a")] {
            edit.addItem(withTitle: name, action: Selector(action), keyEquivalent: key)
        }
        let view = menu("工作台")
        for (i,title) in ["写脚本","案例拆解","创作规律","商业数据","体验日记","发布复盘","技能箱"].enumerated() {
            let item = view.addItem(withTitle: title, action: #selector(tab(_:)), keyEquivalent: "\(i + 1)")
            item.target = self
            item.tag = i
        }
        view.addItem(withTitle: "刷新本机资料", action: #selector(reload), keyEquivalent: "r").target = self
        let windows = menu("窗口")
        windows.addItem(withTitle: "最小化", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        NSApp.windowsMenu = windows
        NSApp.mainMenu = bar
    }
    @objc func tab(_ sender: NSMenuItem) {
        window.makeKeyAndOrderFront(nil)
        web.evaluateJavaScript("studio.tab(\(sender.tag))")
    }
    @objc func newScript() { window.makeKeyAndOrderFront(nil); web.evaluateJavaScript("studio.newScript()") }
    @objc func save() { web.evaluateJavaScript("studio.save()") }
    @objc func reload() { web.evaluateJavaScript("studio.refresh()") }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        NSApp.terminate(nil)
        return false
    }
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if closeApproved { return .terminateNow }
        web.evaluateJavaScript("window.studio?.dirty()") { [weak self] value, _ in
            guard let self else { sender.reply(toApplicationShouldTerminate: true); return }
            if (value as? Bool) == true || self.model?.busy == true || self.model?.exporting == true || self.importing {
                let panel = NSAlert()
                panel.messageText = "还有未保存的内容或正在处理的任务"
                panel.informativeText = "退出后，未保存的修改会丢失，未完成的任务会中断。"
                panel.addButton(withTitle: "返回工作台")
                panel.addButton(withTitle: "仍然退出")
                self.closeApproved = panel.runModal() == .alertSecondButtonReturn
            } else { self.closeApproved = true }
            sender.reply(toApplicationShouldTerminate: self.closeApproved)
        }
        return .terminateLater
    }
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows: Bool) -> Bool {
        window.makeKeyAndOrderFront(nil)
        return true
    }
}
