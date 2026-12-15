import AppKit
import SwiftUI
import UniformTypeIdentifiers
import WebKit

struct CaptureWindow: View {
    @ObservedObject var model: CaptureModel
    var sendToLibrary: (([CreatorCapture]) -> Void)? = nil
    @FocusState private var editingAddress: Bool

    var body: some View {
        VStack(spacing: 0) {
            toolbar
            Divider()
            HSplitView {
                BrowserSurface(page: model.page)
                    .allowsHitTesting(!model.busy)
                    .frame(minWidth: 730, maxWidth: .infinity, maxHeight: .infinity)
                sidebar.frame(minWidth: 245, idealWidth: 270, maxWidth: 340, maxHeight: .infinity)
            }
            Divider()
            HStack(spacing: 9) {
                if model.busy { ProgressView().controlSize(.small) }
                Text(model.status).font(.callout).textSelection(.enabled)
                Spacer()
                if model.busy { Button("停止本次") { model.stopCapture() } }
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 9)
        }
        .onAppear { model.addressText = model.location?.absoluteString ?? CaptureURL.square.absoluteString }
        .onChange(of: model.location) { url in
            if !editingAddress { model.addressText = url?.absoluteString ?? "" }
        }
        .sheet(isPresented: $model.showHomepage) {
            VStack(alignment: .leading, spacing: 12) {
                Text("小红书主页链接").font(.headline)
                TextField("粘贴小红书主页链接", text: $model.homepageDraft)
                    .textFieldStyle(.roundedBorder)
                HStack {
                    Spacer()
                    Button("取消", role: .cancel) { model.showHomepage = false }
                    Button("保存") {
                        model.saveHomepage(model.homepageDraft)
                        model.showHomepage = false
                    }
                    .keyboardShortcut(.defaultAction)
                    .disabled(CaptureURL.homepage(in: model.homepageDraft) == nil)
                }
            }
            .padding(20)
            .frame(width: 490)
        }
    }

    private var toolbar: some View {
        HStack(spacing: 8) {
            Button { model.goBack() } label: { Image(systemName: "chevron.left") }
                .help("返回").disabled(!model.canBack || model.busy)
            Button { model.reload() } label: { Image(systemName: "arrow.clockwise") }
                .help("重新加载").disabled(model.busy)
            Button("博主广场") { model.openSquare() }.disabled(model.busy)
            Button("小红书登录") { model.openAddress("https://www.xiaohongshu.com/explore") }
                .disabled(model.busy)
                .help("仅在需要从博主主页补链接时使用。登录后可返回蒲公英。")
            TextField("蒲公英页面链接", text: $model.addressText)
                .textFieldStyle(.roundedBorder)
                .focused($editingAddress)
                .onSubmit {
                    model.openAddress(model.addressText)
                    editingAddress = false
                }
                .disabled(model.busy)
            if CaptureURL.isSquare(model.location) {
                Button("开始批量采集") { model.captureSearch() }
                    .buttonStyle(.borderedProminent)
                    .disabled(!model.canCaptureSearch)
                    .help("按博主广场当前筛选条件，从第一页采集全部搜索结果")
            } else {
                Button("采集当前博主") { model.captureCurrent() }
                    .buttonStyle(.borderedProminent)
                    .disabled(!model.canCapture)
                    .help("读取当前详情的资料、合作笔记和跨域合作笔记")
            }
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 9)
    }

    private var sidebar: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack {
                Text("采集名单").font(.headline)
                Spacer()
                Text("\(model.records.count) 位").foregroundStyle(.secondary)
            }
            .padding(12)
            Divider()
            if model.records.isEmpty {
                VStack(alignment: .leading, spacing: 6) {
                    Text("在博主广场设置筛选条件").font(.callout.weight(.medium))
                    Text("点「开始批量采集」读取筛选结果，也可以打开详情单独采集。")
                        .font(.callout).foregroundStyle(.secondary)
                }
                .padding(12)
                Spacer()
            } else {
                List(selection: $model.selectedID) {
                    ForEach(model.records) { record in
                        VStack(alignment: .leading, spacing: 4) {
                            Text(record.profile.name).font(.body.weight(.medium)).lineLimit(1)
                            Text("\(record.noteCountLabel)，\(duration(record.seconds))")
                                .font(.caption).foregroundStyle(.secondary)
                            Text("笔记链接 \(record.linkedCount)/\(record.notes.count)")
                                .font(.caption).foregroundStyle(record.linkedCount == record.notes.count ? Color.secondary : .orange)
                            Text("跨域 \(record.notes.filter { $0.crossDomain == .yes }.count) 条 · 待核对 \(record.flaggedCount) 条")
                                .font(.caption).foregroundStyle(record.issues.isEmpty ? Color.secondary : .orange)
                            Text(record.finishedAt.formatted(date: .abbreviated, time: .shortened))
                                .font(.caption2).foregroundStyle(.secondary)
                        }
                        .padding(.vertical, 5)
                        .tag(record.id)
                    }
                    .onDelete { model.remove(at: $0) }
                }
                .listStyle(.sidebar)
            }
            if let record = model.selectedRecord, !record.issues.isEmpty {
                Divider()
                ScrollView {
                    VStack(alignment: .leading, spacing: 4) {
                        ForEach(Array(record.issues.enumerated()), id: \.offset) { _, issue in
                            Text(issue).font(.caption).textSelection(.enabled)
                        }
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(10)
                }
                .frame(maxHeight: 100)
            }
            Divider()
            VStack(alignment: .leading, spacing: 8) {
                Button { model.repairWorkbook() } label: {
                    Label("补齐旧 Excel 笔记链接…", systemImage: "link").frame(maxWidth: .infinity)
                }
                .disabled(model.busy || model.exporting)
                .help("从小红书主页按博主、日期、完整标题核对，另存副本，保留原表")
                if let sendToLibrary {
                    Button {
                        sendToLibrary(model.selectedRecord.map { [$0] } ?? model.records)
                    } label: {
                        Label(model.selectedRecord == nil ? "预览入库 · 全部名单" : "预览入库 · 选中博主", systemImage: "tray.and.arrow.down")
                            .frame(maxWidth: .infinity)
                    }.disabled(model.records.isEmpty || model.busy || model.exporting)
                }
                if let record = model.selectedRecord {
                    HStack {
                        Button("补填主页链接") {
                            model.homepageDraft = record.profile.homepage ?? ""
                            model.showHomepage = true
                        }
                        Button(role: .destructive) {
                            model.removeSelected()
                        } label: { Image(systemName: "minus.circle") }
                        .help("从当前名单移除，已保存的历史快照仍保留在本机")
                    }
                    .disabled(model.busy)
                    Button("导出该博主历史快照") { model.exportHistory() }
                        .disabled(model.busy || model.exporting)
                        .help("每次完成的采集独立留存，含不完整的记录。请按快照 ID 区分，勿累加。")
                }
                if model.hasBatch {
                    Button { model.export(batch: true) } label: {
                        Label("导出本次筛选 Excel", systemImage: "square.and.arrow.up")
                            .frame(maxWidth: .infinity)
                    }
                    .buttonStyle(.borderedProminent)
                    .disabled(!model.canExportBatch)
                }
                Button { model.export() } label: {
                    Label(model.hasBatch ? "导出全部名单" : "导出 Excel", systemImage: "square.and.arrow.up")
                        .frame(maxWidth: .infinity)
                }
                .buttonStyle(.borderedProminent)
                .disabled(model.records.isEmpty || model.busy || model.exporting)
            }
            .padding(12)
        }
    }

    private func duration(_ seconds: Double) -> String { String(format: "%.1f 秒", seconds) }
}

@MainActor
struct BrowserSurface: NSViewRepresentable {
    let page: WKWebView

    func makeNSView(context: Context) -> NSView { NSView() }

    func updateNSView(_ container: NSView, context: Context) {
        guard container.subviews.first !== page else { return }
        for child in container.subviews { child.removeFromSuperview() }
        page.translatesAutoresizingMaskIntoConstraints = false
        container.addSubview(page)
        NSLayoutConstraint.activate([
            page.leadingAnchor.constraint(equalTo: container.leadingAnchor),
            page.trailingAnchor.constraint(equalTo: container.trailingAnchor),
            page.topAnchor.constraint(equalTo: container.topAnchor),
            page.bottomAnchor.constraint(equalTo: container.bottomAnchor),
        ])
    }
}

@MainActor
final class CaptureModel: NSObject, ObservableObject, WKNavigationDelegate, WKUIDelegate {
    @Published private(set) var page: WKWebView
    @Published private(set) var location: URL?
    @Published private(set) var canBack = false
    @Published private(set) var records: [CreatorCapture] = []
    @Published private(set) var busy = false
    @Published private(set) var exporting = false
    @Published private(set) var status = "正在打开蒲公英…"
    @Published private(set) var hasBatch = false
    @Published var selectedID: String?
    @Published var addressText = ""
    @Published var showHomepage = false
    @Published var homepageDraft = ""

    private var squarePage: WKWebView?
    private var pages: [WKWebView] = []
    private var urlObservation: NSKeyValueObservation?
    private var backObservation: NSKeyValueObservation?
    private var cancelled = false
    private var readingSearchLink = false
    private var requestedDetail: URL?
    private var batchRecords: [CreatorCapture] = []
    private var batchMessages: [String] = []
    private let collector: String?
    private let archive: URL
    private let snapshots: SnapshotStore
    private var archiveReadable = true

    var canCapture: Bool { !busy && !exporting && CaptureURL.isDetail(location) && collector != nil }
    var canCaptureSearch: Bool { !busy && !exporting && CaptureURL.isSquare(location) && collector != nil }
    var canExportBatch: Bool { !busy && !exporting && !batchRecords.isEmpty }
    var selectedRecord: CreatorCapture? { records.first { $0.id == selectedID } }

    override init() {
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .default()
        page = WKWebView(frame: .zero, configuration: configuration)
        collector = Bundle.main.url(forResource: "Collector", withExtension: "js")
            .flatMap { try? String(contentsOf: $0, encoding: .utf8) }
        let appSupport = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        #if STANDALONE
        let folder = appSupport.appendingPathComponent("PgyCreatorCaptureV2", isDirectory: true)
        #else
        let folder = appSupport.appendingPathComponent("BiandaoStudio/Collector", isDirectory: true)
        #endif
        archive = folder.appendingPathComponent("collection.json")
        snapshots = SnapshotStore(directory: folder.appendingPathComponent("snapshots", isDirectory: true))
        super.init()
        if let data = try? Data(contentsOf: archive),
           let saved = try? JSONDecoder().decode([CreatorCapture].self, from: data) {
            records = saved.map { record in
                var restored = record
                if restored.profile.copiedDailyMedians { restored.profile.cooperation = nil }
                return restored
            }
        } else if FileManager.default.fileExists(atPath: archive.path) {
            archiveReadable = false
        }
        squarePage = page
        show(page)
        page.load(URLRequest(url: CaptureURL.square))
    }

    private func show(_ webView: WKWebView) {
        page = webView
        webView.navigationDelegate = self
        webView.uiDelegate = self
        webView.allowsBackForwardNavigationGestures = true
        location = webView.url
        canBack = !pages.isEmpty || webView.canGoBack
        urlObservation = webView.observe(\.url, options: .new) { [weak self] _, _ in
            Task { @MainActor in self?.refreshNavigation() }
        }
        backObservation = webView.observe(\.canGoBack, options: .new) { [weak self] _, _ in
            Task { @MainActor in self?.refreshNavigation() }
        }
    }

    private func refreshNavigation() {
        location = page.url
        canBack = !pages.isEmpty || page.canGoBack
    }

    func goBack() {
        if let parent = pages.popLast() {
            show(parent)
            status = "已返回蒲公英页面。"
        } else if page.canGoBack {
            page.goBack()
        }
    }

    func reload() { page.reload() }

    func openSquare() {
        pages = []
        let root = squarePage ?? page
        show(root)
        if root.url?.path != CaptureURL.square.path {
            root.load(URLRequest(url: CaptureURL.square))
        }
    }

    func openAddress(_ value: String) {
        let input = value.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let url = URL(string: input), CaptureURL.isPlatform(url) else {
            status = "请输入小红书或蒲公英的 HTTPS 链接。"
            return
        }
        page.load(URLRequest(url: url))
    }

    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for navigationAction: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        guard webView === page, navigationAction.targetFrame == nil else { return nil }
        if busy {
            rememberSearchLink(navigationAction.request.url)
            return nil
        }
        if let destination = navigationAction.request.url, destination.scheme != "about",
           !CaptureURL.isPlatform(destination), navigationAction.navigationType == .linkActivated {
            if destination.scheme == "https" { NSWorkspace.shared.open(destination) }
            return nil
        }
        let popup = WKWebView(frame: .zero, configuration: configuration)
        pages.append(webView)
        show(popup)
        return popup
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if readingSearchLink && webView === page && action.targetFrame?.isMainFrame == true {
            rememberSearchLink(action.request.url)
            decisionHandler(.cancel)
        } else {
            decisionHandler(.allow)
        }
    }

    private func rememberSearchLink(_ url: URL?) {
        if readingSearchLink && CaptureURL.isDetail(url) { requestedDetail = url }
    }

    func webViewDidClose(_ webView: WKWebView) {
        if webView === page, !pages.isEmpty { goBack() }
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard webView === page, !busy else { return }
        refreshNavigation()
        if !archiveReadable {
            status = "本地 V2 名单无法读取，已保护原名单。新采集仍可保存独立快照或导出。"
        } else if canCapture {
            status = "已打开博主详情，可以开始采集。"
        } else if CaptureURL.isSquare(webView.url) {
            status = "设置好筛选条件后，点「开始批量采集」。"
        } else {
            status = "请登录蒲公英，再打开博主广场。"
        }
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        if webView === page, !busy, (error as NSError).code != NSURLErrorCancelled {
            status = "页面加载失败。\(error.localizedDescription)"
        }
    }

    func captureCurrent() {
        guard canCapture, let collector else { return }
        let target = page
        cancelled = false
        busy = true
        Task { @MainActor in
            defer { busy = false }
            do {
                let capture = try await captureDetail(target, collector: collector, started: Date())
                let result = store(capture)
                if result.changed && !persist() { return }
                if let issue = result.notice { status = issue; return }
                let elapsed = String(format: "%.1f", capture.seconds)
                if capture.notesUnread {
                    status = "\(capture.profile.name)的资料已保存，合作笔记未读到。"
                } else {
                    let state = capture.issues.isEmpty ? "采集完成" : "已保存，部分字段待核对"
                    status = "\(capture.profile.name)\(state)。\(capture.noteCountLabel)，笔记链接 \(capture.linkedCount)/\(capture.notes.count)，用时 \(elapsed) 秒。"
                }
            } catch {
                status = cancelled ? "已停止本次采集。" : "采集未完成。\(message(error))"
            }
        }
    }

    private func captureDetail(_ target: WKWebView, collector: String, started: Date, prefix: String = "",
                               name: String? = nil) async throws -> CreatorCapture {
        try checkActive(target)
        status = prefix + "正在读取资料及日常、合作笔记中位数…"
        let expectedPath = target.url?.path
        func stillOnCreator() throws {
            try checkActive(target)
            guard target.url?.path == expectedPath else { throw CaptureFailure("博主页面已变化，停止合并本次数据。") }
        }
        let input = name.map { ["name": $0] } ?? [:]
        let profile: CreatorProfile = try await read("overview", on: target, collector: collector, input: input)
        try stillOnCreator()
        status = prefix + "正在读取「\(profile.name)」的合作笔记…"
        let ordinary = await scan("notes", on: target, collector: collector)
        try stillOnCreator()
        if let issue = ordinary.warnings.first(where: accessPaused) { throw CaptureFailure(issue) }
        status = prefix + "正在读取跨域合作笔记和外溢进店指标…"
        let cross = await scan("cross", on: target, collector: collector)
        try stillOnCreator()
        if let issue = cross.warnings.first(where: accessPaused) { throw CaptureFailure(issue) }
        var capture = useSavedHomepage(in: CaptureMatcher.merge(profile: profile, ordinary: ordinary,
                                                                 crossDomain: cross, startedAt: started))
        if capture.notes.contains(where: { $0.noteID == nil && !$0.matchConflict }), let uid = capture.profileUID {
            do {
                status = prefix + "正在从小红书主页核对缺失的链接…"
                let entries = try await ProfileReader.fetch(uid: uid, cancelled: { self.cancelled }) { count in
                    self.status = prefix + "已读取 \(count) 条主页记录，正在核对缺失链接…"
                }
                capture.fillLinks(uid: uid, from: entries)
            } catch {
                capture.warnings.append("主页补链未完成。\(message(error))")
            }
            try stillOnCreator()
            capture.seconds = Date().timeIntervalSince(started)
        }
        return capture
    }

    private func useSavedHomepage(in capture: CreatorCapture) -> CreatorCapture {
        var updated = capture
        if updated.profile.homepage == nil {
            updated.profile.homepage = records.first { $0.id == capture.id }?.profile.homepage
        }
        return updated
    }

    private func store(_ input: CreatorCapture, batch: Bool = false) -> (changed: Bool, notice: String?, failed: Bool) {
        selectedID = input.id
        let capture = useSavedHomepage(in: input)
        do {
            try snapshots.append(capture)
        } catch {
            let notice = "快照写入失败，未覆盖原记录。请导出本次数据。\(error.localizedDescription)"
            if !records.contains(where: { $0.id == capture.id }) {
                records.append(capture)
                return (true, notice, true)
            }
            if !batch {
                // Single capture can be exported even when history storage is unavailable.
                batchRecords = [capture]
                batchMessages = [notice]
                hasBatch = true
            }
            return (false, notice, true)
        }
        if let old = records.firstIndex(where: { $0.id == capture.id }) {
            let prior = records[old]
            if (!capture.completeLists && prior.completeLists) ||
               (!capture.profile.hasCompleteCooperation && prior.profile.hasCompleteCooperation) ||
               (!capture.warnings.isEmpty && prior.warnings.isEmpty) {
                return (false, "本次有缺项，已单独保存快照。名单仍显示上次记录，可导出历史核对。", false)
            }
            records[old] = capture
        } else {
            records.append(capture)
        }
        return (true, nil, false)
    }

    func captureSearch() {
        guard canCaptureSearch, let collector else { return }
        let source = page
        let started = Date()
        cancelled = false
        busy = true
        hasBatch = false
        batchRecords = []
        batchMessages = []
        status = "正在读取当前筛选结果…"

        Task { @MainActor in
            var pendingSave = false
            var triedPaths = Set<String>()
            var collectedIDs = Set<String>()
            var failures: [String] = []
            var problem: String?
            var expected: Int?
            var attempted = 0
            var seenPages = Set<String>()

            do {
                var results: CreatorSearchPage = try await read("searchFirst", on: source, collector: collector)
                expected = results.total
                while true {
                    try checkSearch(source)
                    guard seenPages.insert(results.signature).inserted else {
                        throw CaptureFailure("页面返回了重复的筛选结果。")
                    }
                    for (index, name) in results.names.enumerated() {
                        try checkSearch(source)
                        let startedCreator = Date()
                        let next = attempted + 1
                        let progress = expected.map { "\(next)/\($0)" } ?? "\(next)"
                        let prefix = "第 \(results.number) 页 · \(progress) 位 · "
                        do {
                            status = prefix + "正在打开「\(name)」…"
                            let url = try await searchLink(index, in: results, source: source, collector: collector)
                            guard triedPaths.insert(url.path).inserted else { continue }
                            attempted += 1
                            let detail = WKWebView(frame: .zero, configuration: source.configuration)
                            show(detail)
                            defer {
                                detail.stopLoading()
                                show(source)
                            }
                            detail.load(URLRequest(url: url))
                            try await waitForDetail(detail, expected: url)
                            let capture = try await captureDetail(detail, collector: collector, started: startedCreator,
                                                                  prefix: prefix, name: name)
                            if collectedIDs.insert(capture.id).inserted {
                                let record = useSavedHomepage(in: capture)
                                let result = store(record, batch: true)
                                if result.changed { pendingSave = true }
                                if result.failed, let issue = result.notice { failures.append(issue) }
                                batchRecords.append(record)
                            }
                        } catch {
                            if cancelled || accessPaused(message(error)) { throw error }
                            failures.append("「\(name)」第 \(results.number) 页 · \(message(error))")
                        }
                    }
                    if pendingSave && persist() { pendingSave = false }
                    try checkSearch(source)
                    if !results.hasNext {
                        if let expected, attempted != expected {
                            problem = "页面显示 \(expected) 位，已确认 \(attempted) 个博主详情入口。"
                        } else if expected == nil && !results.endConfirmed {
                            problem = "页面未显示结果总数，未能确认是否已到最后一页。"
                        }
                        break
                    }
                    status = "已读取 \(batchRecords.count) 位，正在打开搜索结果第 \(results.number + 1) 页…"
                    results = try await read("searchNext", on: source, collector: collector, input: results.arguments)
                    if let expected, let total = results.total, expected != total {
                        throw CaptureFailure("搜索结果总数在翻页时变化，请重新核对筛选结果。")
                    }
                    if expected == nil { expected = results.total }
                }
            } catch {
                if !cancelled { problem = message(error) }
            }

            if page !== source { show(source) }
            if pendingSave && !persist() { failures.append(status) }
            let partial = batchRecords.filter { !$0.issues.isEmpty }.count
            let count = batchRecords.count
            let total = expected.map { " / \($0)" } ?? ""
            let label = cancelled ? "批量采集已停止" : (failures.isEmpty && problem == nil ? "批量采集结束" : "批量采集未完成")
            let remaining = partial == 0 ? "" : "，其中 \(partial) 位有字段待核对"
            let failed = failures.isEmpty ? "" : "，\(failures.count) 项失败"
            let elapsed = String(format: "%.1f", Date().timeIntervalSince(started))
            let links = batchRecords.reduce(0) { $0 + $1.linkedCount }
            let rows = batchRecords.reduce(0) { $0 + $1.notes.count }
            let summary = "\(label)，已读取 \(count)\(total) 位\(remaining)\(failed)，笔记链接 \(links)/\(rows)，用时 \(elapsed) 秒。"
            batchMessages = [summary] + [problem].compactMap { $0 } + failures
            status = summary + (problem ?? failures.first ?? "")
            hasBatch = !batchRecords.isEmpty
            busy = false
        }
    }

    private func checkSearch(_ source: WKWebView) throws {
        if cancelled { throw CancellationError() }
        guard page === source, CaptureURL.isSquare(source.url) else {
            throw CaptureFailure("已离开当前筛选结果。")
        }
    }

    private func searchLink(_ index: Int, in results: CreatorSearchPage, source: WKWebView, collector: String) async throws -> URL {
        struct Link: Decodable { let url: URL? }
        readingSearchLink = true
        requestedDetail = nil
        defer {
            readingSearchLink = false
            requestedDetail = nil
        }
        var input = results.arguments
        input["index"] = index
        let link: Link = try await read("searchOpen", on: source, collector: collector, input: input)
        try checkSearch(source)
        guard let url = link.url ?? requestedDetail, CaptureURL.isDetail(url) else {
            throw CaptureFailure("没有打开可识别的蒲公英详情链接。")
        }
        return url
    }

    private func waitForDetail(_ detail: WKWebView, expected: URL) async throws {
        let deadline = Date().addingTimeInterval(35)
        while Date() < deadline {
            if cancelled { throw CancellationError() }
            if let url = detail.url {
                if CaptureURL.isDetail(url), url.path == expected.path,
                   let path = try? await detail.evaluateJavaScript("document.readyState !== 'loading' && location.pathname") as? String,
                   path == expected.path { return }
                if (url.path + (url.host ?? "")).contains(/(?i)login|captcha|verify/) {
                    throw CaptureFailure("蒲公英要求登录或验证，采集已暂停。")
                }
            }
            try await Task.sleep(nanoseconds: 200_000_000)
        }
        throw CaptureFailure("蒲公英详情加载超时。")
    }

    func stopCapture() {
        cancelled = true
        page.evaluateJavaScript("window.__pgyCaptureStopped = true")
        status = "正在停止本次采集…"
    }

    private func checkActive(_ target: WKWebView) throws {
        if cancelled { throw CancellationError() }
        guard page === target, CaptureURL.isDetail(target.url) else {
            throw CaptureFailure("蒲公英详情已关闭或要求重新登录，采集已暂停。")
        }
    }

    private struct CaptureFailure: LocalizedError {
        let text: String
        init(_ text: String) { self.text = text }
        var errorDescription: String? { text }
    }

    private func accessPaused(_ text: String) -> Bool {
        text.contains("采集已暂停")
    }

    private func read<T: Decodable>(_ phase: String, on target: WKWebView, collector: String, input: [String: Any] = [:]) async throws -> T {
        let result = try await target.callAsyncJavaScript("return await (\(collector))(phase, input);",
                                                          arguments: ["phase": phase, "input": input], in: nil, contentWorld: .page)
        guard let result, JSONSerialization.isValidJSONObject(result) else {
            throw CocoaError(.coderInvalidValue, userInfo: [NSLocalizedDescriptionKey: "页面没有返回可读取的数据。"])
        }
        return try JSONDecoder().decode(T.self, from: JSONSerialization.data(withJSONObject: result))
    }

    private func scan(_ phase: String, on target: WKWebView, collector: String) async -> NoteScan {
        do {
            let progress = Task { @MainActor in
                guard phase == "notes" else { return }
                let label = status
                while !Task.isCancelled && !cancelled {
                    try? await Task.sleep(nanoseconds: 900_000_000)
                    if Task.isCancelled || cancelled { return }
                    if let n = try? await target.evaluateJavaScript("window.__pgyLinkProgress || 0") as? Int,
                       n > 0, !Task.isCancelled, !cancelled {
                        status = label + " 正在核对第 \(n) 个详情链接"
                    }
                }
            }
            defer { progress.cancel() }
            return try await read(phase, on: target, collector: collector, input: ["noteDetails": phase == "notes"])
        } catch {
            return .failed(message(error))
        }
    }

    private func message(_ error: Error) -> String {
        let nsError = error as NSError
        return (nsError.userInfo["WKJavaScriptExceptionMessage"] as? String) ?? error.localizedDescription
    }

    func saveHomepage(_ input: String) {
        guard let id = selectedID, let index = records.firstIndex(where: { $0.id == id }),
              let link = CaptureURL.homepage(in: input) else { return }
        records[index].profile.homepage = link
        if persist() { status = "已保存小红书主页链接。" }
    }

    func removeSelected() {
        guard let id = selectedID, let position = records.firstIndex(where: { $0.id == id }) else { return }
        remove(at: IndexSet(integer: position))
    }

    func remove(at offsets: IndexSet) {
        guard !busy else { return }
        records.remove(atOffsets: offsets)
        if selectedRecord == nil { selectedID = nil }
        persist()
    }

    @discardableResult
    private func persist() -> Bool {
        guard archiveReadable else {
            status = "本地 V2 名单无法读取，已阻止覆盖。可以导出当前采集数据。"
            return false
        }
        do {
            try FileManager.default.createDirectory(at: archive.deletingLastPathComponent(), withIntermediateDirectories: true)
            let data = try JSONEncoder().encode(records)
            try data.write(to: archive, options: .atomic)
            return true
        } catch {
            status = "本地名单写入失败。你仍可导出当前 Excel。\(error.localizedDescription)"
            return false
        }
    }

    func repairWorkbook() {
        guard !busy && !exporting else { return }
        let fileType = UTType(filenameExtension: "xlsx") ?? .data
        let picker = NSOpenPanel()
        picker.allowedContentTypes = [fileType]
        picker.title = "选择蒲公英 V2 导出的 Excel"
        picker.message = "用博主主页核对缺失的笔记链接，只会另存新文件。"
        guard picker.runModal() == .OK, let source = picker.url else { return }
        let save = NSSavePanel()
        save.allowedContentTypes = [fileType]
        save.directoryURL = source.deletingLastPathComponent()
        save.nameFieldStringValue = source.deletingPathExtension().lastPathComponent + "-已补笔记链接.xlsx"
        save.message = "选择新文件名。已有文件不会被覆盖。"
        guard save.runModal() == .OK, let destination = save.url else { return }
        guard !FileManager.default.fileExists(atPath: destination.path) else {
            status = "文件已存在，请另选名称。原表未修改。"
            return
        }
        busy = true
        cancelled = false
        status = "正在核对 Excel 里的博主主页和笔记链接…"
        Task { @MainActor in
            defer { busy = false }
            do {
                let book = try await Services.python("backfill", args: ["list", source.path])
                guard let authors = book["authors"] as? [Object], !authors.isEmpty else {
                    status = "没有可补的缺失链接，请确认原表有可核对的博主主页。"
                    return
                }
                var directories: [Object] = []
                for author in authors {
                    if cancelled { throw CancellationError() }
                    guard let uid = author["uid"] as? String else { continue }
                    let name = author["name"] as? String ?? "博主"
                    status = "正在读取「\(name)」的公开笔记…"
                    let notes = try await ProfileReader.fetch(uid: uid, cancelled: { self.cancelled }) { count in
                        self.status = "「\(name)」已读取 \(count) 条主页记录，正在核对笔记链接…"
                    }
                    directories.append(["uid":uid, "notes":notes.map { ["id":$0.id, "title":$0.title, "date":$0.date] }])
                }
                if cancelled { throw CancellationError() }
                let payload = try JSONSerialization.data(withJSONObject: ["authors":directories])
                status = "正在写入 Excel 副本…"
                let result = try await Services.python("backfill", args: ["repair", source.path, destination.path], input: payload)
                status = "已另存「\(destination.lastPathComponent)」。补齐 \(result["added"] ?? 0) 条，链接 \(result["linked"] ?? 0)/\(result["total"] ?? 0)，仍缺 \(result["missing"] ?? 0) 条。"
            } catch {
                status = cancelled ? "已停止补链。原表未修改。" : "未能补齐链接。\(message(error))"
            }
        }
    }

    func exportHistory() {
        guard let id = selectedID, !busy, !exporting else { return }
        do {
            let history = try snapshots.history(for: id)
            guard !history.isEmpty else { status = "这位博主还没有历史快照。"; return }
            export(history: history)
        } catch {
            status = "历史快照读取失败，未导出。\(error.localizedDescription)"
        }
    }

    func export(batch: Bool = false, history: [CreatorCapture]? = nil) {
        let captured = history ?? (batch ? batchRecords : records)
        let messages = history != nil ? ["同一博主的多次快照，请按快照 ID 分开查看。累计指标不可相加。"]
                                      : (batch ? batchMessages : [])
        let unit = history != nil ? "份快照" : "位博主"
        guard !captured.isEmpty, !busy, !exporting else { return }
        let panel = NSSavePanel()
        panel.allowedContentTypes = [UTType(filenameExtension: "xlsx") ?? .data]
        panel.nameFieldStringValue = history != nil ? "蒲公英V2-历史快照.xlsx"
            : (batch ? "蒲公英V2-本次筛选结果.xlsx" : "蒲公英V2-采集结果.xlsx")
        panel.canCreateDirectories = true
        panel.begin { [weak self] result in
            guard result == .OK, let destination = panel.url, let self else { return }
            self.exporting = true
            self.status = "正在导出 \(captured.count) \(unit)…"
            Task { @MainActor in
                defer { self.exporting = false }
                do {
                    try await Task.detached { try CaptureWorkbook.write(captured, to: destination, summary: messages) }.value
                    self.status = "已导出 \(captured.count) \(unit)到「\(destination.lastPathComponent)」。"
                } catch {
                    self.status = "Excel 导出失败。\(error.localizedDescription)"
                }
            }
        }
    }
}
