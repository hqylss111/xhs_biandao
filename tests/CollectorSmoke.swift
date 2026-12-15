import AppKit
import Darwin
import Foundation
import WebKit

@MainActor
private final class FixtureLoader: NSObject, WKNavigationDelegate {
    private var pending: CheckedContinuation<Void, Error>?

    func load(_ html: String, in page: WKWebView) async throws {
        page.navigationDelegate = self
        try await withCheckedThrowingContinuation { continuation in
            pending = continuation
            page.loadHTMLString(html, baseURL: nil)
        }
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        pending?.resume()
        pending = nil
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        pending?.resume(throwing: error)
        pending = nil
    }
}

@main
private struct SmokeTest {
    private struct Observations: Decodable {
        let profile: CreatorProfile
        let notes: NoteScan
        let cross: NoteScan
    }

    @MainActor
    static func main() throws {
        guard CommandLine.arguments.count == 3 else { throw CocoaError(.fileReadInvalidFileName) }
        let input = URL(fileURLWithPath: CommandLine.arguments[1])
        let output = URL(fileURLWithPath: CommandLine.arguments[2])
        if CommandLine.arguments[1] == "--model-only" {
            try verifyOffline(output: output)
            return
        }
        if input.pathExtension == "json" {
            let observations = try JSONDecoder().decode(Observations.self, from: Data(contentsOf: input))
            try verify(observations, output: output, started: Date())
            return
        }
        let script = try String(contentsOf: input, encoding: .utf8)
        let application = NSApplication.shared
        application.setActivationPolicy(.prohibited)
        Task { @MainActor in
            do {
                try await testWebKit(script, output: output)
                exit(0)
            } catch {
                fputs(error.localizedDescription + "\n", stderr)
                exit(1)
            }
        }
        Task { @MainActor in
            try? await Task.sleep(nanoseconds: 65000000000)
            fputs("本地 WebKit 测试页加载超时。\n", stderr)
            exit(2)
        }
        application.run()
    }

    @MainActor
    private static func testWebKit(_ script: String, output: URL) async throws {
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        let webView = WKWebView(frame: NSRect(x: 0, y: 0, width: 1000, height: 700), configuration: configuration)
        let loader = FixtureLoader()
        try await loader.load(fixture, in: webView)

        func read<T: Decodable>(_ phase: String) async throws -> T {
            let location = "https://pgy.xiaohongshu.com/solar/pre-trade/blogger-detail/000000000000000000000000"
            let js = "const location = new URL(fixtureURL); return await (\(script))(phase, {noteDetails:true});"
            let result = try await webView.callAsyncJavaScript(js,
                                                              arguments: ["fixtureURL": location, "phase": phase],
                                                              in: nil, contentWorld: .page)
            return try JSONDecoder().decode(T.self, from: JSONSerialization.data(withJSONObject: result!))
        }
        let started = Date()
        _ = try await webView.evaluateJavaScript("showDetail(1)")
        let profile: CreatorProfile = try await read("overview")
        _ = try await webView.evaluateJavaScript("window.showNoRecentCooperation()")
        let noRecentCooperation: CreatorProfile = try await read("overview")
        let absent = noRecentCooperation.cooperation
        try require([absent?.exposure, absent?.reads, absent?.interactions].allSatisfy { $0 == "-" } &&
                    absent?.explicitlyEmpty == true && absent?.overflowLabel == nil,
                    "平台明确暂无合作数据时保留占位符且不推断单位")
        try require(noRecentCooperation.exposure == profile.exposure, "暂无合作数据时仍读取日常曝光")
        _ = try await webView.evaluateJavaScript("window.useDelayedCooperation()")
        let delayed: CreatorProfile = try await read("overview")
        try require(delayed.cooperation?.exposure == "60,927" && delayed.cooperation?.reads == "11,198" &&
                    delayed.cooperation?.interactions == "1,023" && delayed.cooperation?.overflowUnknown == "133",
                    "外溢列已经出现但三项仍是日常值时继续等待")
        _ = try await webView.evaluateJavaScript("window.showBothMedians()")
        let both: CreatorProfile = try await read("overview")
        try require(both.cooperation?.overflowCount == "50" && both.cooperation?.overflowPeople == "40" &&
                    both.cooperation?.overflowUnknown == nil, "概览双指标同时出现时不覆盖")
        let notes: NoteScan = try await read("notes")
        try require(notes.complete && notes.notes.count == 3, "详情分页完整 \(notes.warnings)")
        try require(notes.notes.map(\.id) == (1...3).map { String(format: "%024d", $0) } &&
                    notes.notes.map(\.linkSource) == ["详情复制", nil, "详情复制"], "逐条读取详情复制按钮，列表已有 ID 时跳过")
        let clean = try await webView.evaluateJavaScript("""
            !document.querySelector("aside") && !window.unwanted && window.copies === 2 &&
            document.execCommand === window.oldCopy && (!navigator.clipboard || navigator.clipboard.writeText === window.oldWrite)
            """)
        try require(clean as? Bool == true, "关闭详情、恢复复制函数且不触碰其他操作")
        let cross: NoteScan = try await read("cross")
        try require(cross.notes.first?.overflowLabel == "外溢进店量|外溢进店人数" &&
                    cross.notes.first?.overflowPeople == "0", "跨域卡片双指标同时出现时不覆盖")
        try require(notes.notes[1].contentType == "视频笔记" && notes.notes[1].promotion == "含推广流量" &&
                    notes.notes[0].promotion == nil, "只保留实际展示的类型与推广标记")
        try verify(Observations(profile: profile, notes: notes, cross: cross), output: output, started: started)
        _ = try await webView.evaluateJavaScript("window.failedCopy = true; void 0")
        let failed: NoteScan = try await read("notes")
        let closed = try await webView.evaluateJavaScript("window.copies === 3 && !document.querySelector('aside') && !window.unwanted")
        try require(failed.complete && failed.notes.map(\.id) == [nil, notes.notes[1].id, nil] && closed as? Bool == true,
                    "详情日期不符时不点击复制，复制为空时不借用其他行链接")
        try await verifySearch(script, in: webView, loader: loader)
    }

    @MainActor
    private static func verifySearch(_ script: String, in page: WKWebView, loader: FixtureLoader) async throws {
        try await loader.load(searchFixture, in: page)
        struct SearchLink: Decodable { var url: URL? }
        func read<T: Decodable>(_ phase: String, input: [String: Any] = [:]) async throws -> T {
            let js = "const location = new URL(squareURL); return await (\(script))(phase, input);"
            let result = try await page.callAsyncJavaScript(js,
                arguments: ["squareURL": CaptureURL.square.absoluteString, "phase": phase, "input": input],
                in: nil, contentWorld: .page)
            return try JSONDecoder().decode(T.self, from: JSONSerialization.data(withJSONObject: result!))
        }
        let first: CreatorSearchPage = try await read("searchFirst")
        try require(first.number == 1 && first.total == 2 && first.names == ["第一个博主"] && first.hasNext,
                    "批量采集从第一搜索结果页开始")
        var firstInput = first.arguments
        firstInput["index"] = 0
        let link1: SearchLink = try await read("searchOpen", input: firstInput)
        try require(link1.url?.lastPathComponent == "sample1", "读取结果里的普通详情链接")
        let second: CreatorSearchPage = try await read("searchNext", input: first.arguments)
        try require(second.number == 2 && second.names == ["第二个博主"] && !second.hasNext && second.endConfirmed,
                    "等待第二页结果并识别末页")
        var secondInput = second.arguments
        secondInput["index"] = 0
        let link2: SearchLink = try await read("searchOpen", input: secondInput)
        try require(link2.url?.lastPathComponent == "sample2", "点击博主名称取得弹窗链接")
        _ = try await page.evaluateJavaScript("window.renderSearch(1, true)")
        let empty: CreatorSearchPage = try await read("searchFirst")
        try require(empty.names.isEmpty && empty.total == 0, "明确无结果时不读取详情")
        print("通过：从筛选结果首页开始、识别两种详情入口、等待下一页及确认末页与无结果。")
    }

    private static let searchFixture = #"""
    <!doctype html><meta charset="utf-8">
    <div id="search">
      <span id="total">推荐 2 位博主</span>
      <table><thead><tr><th>博主信息</th></tr></thead></table>
      <table><thead style="visibility: hidden"><tr><th>博主信息</th></tr></thead><tbody id="creators"></tbody></table>
      <nav class="pagination">
        <button id="one" onclick="change(1)">1</button>
        <button id="two" onclick="change(2)">2</button>
        <button id="next" aria-label="下一页" onclick="change(2)">›</button>
        <label>跳至 <input type="text"> 页</label>
      </nav>
    </div>
    <script>
      function change(page) {
        const busy = document.getElementById("search");
        busy.setAttribute("aria-busy", "true");
        setTimeout(() => { renderSearch(page); busy.removeAttribute("aria-busy"); }, 500);
      }
      function renderSearch(page, empty = false) {
        one.setAttribute("aria-current", page === 1 ? "page" : "false");
        two.setAttribute("aria-current", page === 2 ? "page" : "false");
        two.hidden = empty;
        next.disabled = page === 2 || empty;
        total.textContent = empty ? "推荐 0 位博主" : "推荐 2 位博主";
        const first = '<a href="https://pgy.xiaohongshu.com/solar/pre-trade/blogger-detail/sample1">第一个博主</a>';
        const second = "<div class='blogger-name' onclick='window.open(\"https://pgy.xiaohongshu.com/solar/pre-trade/blogger-detail/sample2\")'>第二个博主</div>";
        creators.innerHTML = "<tr><td>" + (empty ? "暂无数据" : page === 1 ? first : second) + "</td></tr>";
      }
      renderSearch(2);
    </script>
    """#

    // No browser or account is needed for the model, history and Excel regression tests.
    private static func verifyOffline(output: URL) throws {
        let profile = CreatorProfile(name: "离线测试", id: "000123", homepage: nil,
            pgy: "https://pgy.xiaohongshu.com/solar/pre-trade/blogger-detail/fixture",
            exposure: "1000", reads: "300", interactions: "80",
            cooperation: CooperationMedians(exposure: "800", reads: "180", interactions: "40",
                verified: true, overflowLabel: "外溢进店量中位数|外溢进店人数中位数", overflowCount: "80", overflowPeople: "62"))
        func note(_ id: String?, _ title: String, _ count: String? = nil, _ people: String? = nil,
                  _ cover: String? = nil) -> NoteObservation {
            let names = [count == nil ? nil : "外溢进店量", people == nil ? nil : "外溢进店人数"].compactMap { $0 }
            return NoteObservation(id: id, link: id.map { "https://www.xiaohongshu.com/explore/" + $0 },
                cover: cover, date: "2026-11-03", title: title, reads: "969", likes: "11", saves: "8",
                overflowLabel: names.isEmpty ? nil : names.joined(separator: "|"), overflowCount: count,
                overflowPeople: people, contentType: "视频笔记", promotion: count == nil ? nil : "含推广流量")
        }
        func merge(_ ordinary: [NoteObservation], _ cross: [NoteObservation], _ complete: Bool = true) -> CreatorCapture {
            CaptureMatcher.merge(profile: profile, ordinary: NoteScan(notes: ordinary, complete: true, warnings: []),
                crossDomain: NoteScan(notes: cross, complete: complete, warnings: complete ? [] : ["测试部分失败"]),
                startedAt: Date())
        }
        let ids = (1...6).map { String(format: "%024d", $0) }
        let ordinary = [note(ids[0], "双指标"), note(ids[1], "仅人数"), note(nil, "无ID"),
                        note(ids[2], "原值"), note(ids[3], "缺失"), note(ids[4], "非跨域")]
        let cross = [note(ids[1], "仅人数", nil, "13"), note(ids[0], "双指标", "0", "0"),
                     note(nil, "无ID", "1000"), note(ids[2], "原值", "1.3万+"), note(ids[3], "缺失", "-")]
        let sample = merge(ordinary, cross)
        let list = sample.notes
        try require(sample.completeLists && list.count == 6 && list[0].noteID == ids[0] &&
                    list[0].overflowCount == "0" && list[0].overflowPeople == "0" && list[0].matchMethod == "笔记ID" &&
                    list[0].promotion == "含推广流量" && list[0].captureStatus == "已采集", "按 ID 合并双指标及零值")
        try require(list[1].overflowCount == nil && list[1].overflowPeople == "13" &&
                    list[1].promotion == nil && list[1].captureStatus == "已采集", "人数不混入量且未知推广不猜测")
        try require(list[2].matchMethod == "日期+标题" && list[2].qualityFlags.contains { $0.contains("大于阅读") },
                    "无 ID 唯一标题、异常值提示")
        try require(list[3].overflowCount == "1.3万+" && list[3].qualityFlags.contains { $0.contains("非精确") },
                    "保留近似原值")
        try require(list[4].captureStatus == "未展示" && list[4].overflowCount == "-" &&
                    list[5].crossDomain == .no && list[5].overflowCount == nil, "未展示与非跨域分开")
        let partial = merge(ordinary, cross, false)
        try require(!partial.completeLists && partial.notes[5].crossDomain == .unverified, "跨域读取不全不判否")
        let mismatch = merge([note(ids[0], "同标题")], [note(ids[1], "同标题", "9")])
        try require(mismatch.notes.count == 2 && mismatch.notes.allSatisfy { $0.matchConflict } &&
                    mismatch.notes[0].overflowCount == nil, "ID 冲突不合并")
        let duplicate = merge([note(nil, "重复"), note(nil, "重复")], [note(nil, "重复", "2")])
        try require(duplicate.notes.count == 3 && duplicate.notes[0].overflowCount == nil, "重名不猜")
        try require(mismatch.notes.allSatisfy { $0.link == nil }, "冲突不生成笔记链接")
        let uid = "0123456789abcdef01234567"
        var fixed = sample
        fixed.profile.homepage = "https://www.xiaohongshu.com/user/profile/" + uid
        let item = ProfileNote(id: ids[5], title: "无ID", date: "2026-11-03")
        fixed.fillLinks(uid: uid, from: [item, ProfileNote(id: ids[4], title: item.title, date: item.date)])
        fixed.fillLinks(uid: ids[5], from: [item])
        try require(fixed.notes[2].link == nil, "不同博主或同日同名不补")
        fixed.fillLinks(uid: uid, from: [item])
        try require(fixed.linkedCount == 6 && fixed.notes[2].link == "https://www.xiaohongshu.com/explore/" + ids[5] &&
                    !fixed.notes[2].qualityFlags.contains("缺笔记ID") &&
                    fixed.notes[2].qualityFlags.contains { $0.contains("大于阅读") }, "补链后保留其他核对提示")
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent("pgy-test-" + UUID().uuidString)
        let store = SnapshotStore(directory: directory)
        defer { try? FileManager.default.removeItem(at: directory) }
        try store.append(sample)
        try store.append(partial)
        do {
            try store.append(sample)
            try require(false, "禁止覆盖已有快照")
        } catch let error as CocoaError where error.code == .fileWriteFileExists {}
        let history = try store.history(for: profile.id)
        try require(history.count == 2 && Set(history.map(\.snapshotID)).count == 2 &&
                    history.first?.notes[1].overflowPeople == "13", "重采快照可独立回读")
        try CaptureWorkbook.write(history, to: output)
        print("通过：双指标、缺值、真实零、非跨域、ID 冲突、重复、异常值、部分列表、两次快照与导出。")
    }

    private static func verify(_ observations: Observations, output: URL, started: Date) throws {
        let (profile, notes, cross) = (observations.profile, observations.notes, observations.cross)
        try require(profile.name == "测试博主" && profile.id == "000123", "博主姓名和 ID")
        try require(profile.homepage?.contains("/user/profile/") == true, "主页链接")
        try require(profile.exposure == "261,189" && profile.reads == "118,577" &&
                    profile.interactions == "5,933", "日常笔记中位数")
        try require(profile.cooperation?.exposure == "60,927" && profile.cooperation?.reads == "11,198" &&
                    profile.cooperation?.interactions == "1,023" && profile.cooperation?.overflowUnknown == "133" &&
                    profile.cooperation?.overflowCount == nil && profile.cooperation?.overflowPeople == nil,
                    "数据概览的四项合作笔记中位数")
        var legacy = profile
        legacy.cooperation = CooperationMedians(exposure: profile.exposure, reads: profile.reads,
                                                interactions: profile.interactions, overflowUnknown: "-")
        try require(legacy.copiedDailyMedians && !legacy.hasCompleteCooperation,
                    "识别旧文件里日常中位数被复制到合作列的记录")
        try require(notes.complete && notes.notes.count == 3, "普通列表分页 \(notes.warnings)")
        try require(cross.complete && cross.notes.count == 1, "跨域切换 \(cross.warnings)")
        let capture = CaptureMatcher.merge(profile: profile, ordinary: notes, crossDomain: cross, startedAt: started)
        try require(capture.notes.map(\.crossDomain) == [.no, .yes, .no], "按笔记 ID 关联跨域记录")
        try require(capture.notes[1].overflowCount == "0" && capture.notes[1].reads == "969",
                    "保留普通列表数据与外溢进店量为零")
        try require(capture.warnings.isEmpty, "完整数据不产生缺项提示")

        let partial = CaptureMatcher.merge(profile: profile, ordinary: notes,
                                           crossDomain: .failed("模拟加载失败"), startedAt: started)
        try require(partial.notes.allSatisfy { $0.crossDomain == .unverified },
                    "跨域列表失败时不输出否")
        let unread = CaptureMatcher.merge(profile: profile, ordinary: .failed("开关无法识别"),
                                          crossDomain: .failed("开关无法识别"), startedAt: started)
        try require(unread.notesUnread && unread.noteCountLabel == "合作笔记未读到",
                    "读取失败不显示为零条笔记")
        let secondProfile = CreatorProfile(name: "另一位测试博主", id: "000456", homepage: nil,
                                           pgy: profile.pgy, exposure: nil, reads: "18", interactions: "0",
                                           cooperation: CooperationMedians(exposure: "-", reads: "-", interactions: "-", explicitlyEmpty: true))
        let second = CaptureMatcher.merge(profile: secondProfile, ordinary: notes,
                                          crossDomain: .failed("模拟加载失败"), startedAt: started)
        try CaptureWorkbook.write([capture, second], to: output)
        print("通过：日常和合作中位数、合作笔记两页、跨域关联、失败处理和多表导出。")
    }

    private static func require(_ pass: Bool, _ label: String) throws {
        if !pass { throw CocoaError(.coderInvalidValue, userInfo: [NSLocalizedDescriptionKey: "测试失败：\(label)"]) }
    }

    private static let fixture = #"""
    <!doctype html><meta charset="utf-8">
    <style>
      body { font-family: sans-serif; margin: 20px; }
      .pair { display: flex; gap: 20px; }
      .note { width: 400px; margin: 9px 0; }
      .custom-switch { display: inline-block; width: 32px; height: 16px; }
      .custom-switch input { display: none; }
    </style>
    <section>
      <h2 class="blogger-name">测试博主</h2>
      <div><span>小红书号：</span><a href="https://www.xiaohongshu.com/user/profile/000000000000000000000000">000123</a></div>
    </section>
    <nav>
      <button id="showOverview" role="tab" aria-selected="true">数据概览</button>
      <button id="showNotes" role="tab" aria-selected="false">笔记数据</button>
      <button role="tab">粉丝分析</button>
    </nav>
    <section id="overview">
      <h2>笔记数据</h2>
      <button id="scale" aria-selected="true">按规模</button><button id="cost" aria-selected="false">按成本</button>
      <div><button id="dailyMedian" role="tab" aria-selected="false">日常笔记</button><button id="cooperationMedian" role="tab" aria-selected="true">合作笔记</button></div>
      <div id="medianResults"></div>
    </section>
    <section id="notePane" role="tabpanel" hidden>
      <div>
        <button role="tab" id="all">全部类型</button>
        <button role="tab" id="cooperation" aria-selected="false">合作笔记</button>
        <button role="tab">图文笔记</button><button role="tab">视频笔记</button>
      </div>
      <div id="filter" hidden><span class="custom-switch"><input id="cross" type="checkbox"></span><span>仅展示跨域合作笔记</span></div>
      <div id="grid"></div>
      <nav id="paging" hidden>
        <button id="first" aria-current="page">1</button>
        <button id="second">2</button>
        <button id="next">›</button>
      </nav>
    </section>
    <script>
      const showNotes = document.getElementById("showNotes");
      const showOverview = document.getElementById("showOverview");
      const notePane = document.getElementById("notePane");
      const overview = document.getElementById("overview");
      const dailyMedian = document.getElementById("dailyMedian");
      const cooperMedian = document.getElementById("cooperationMedian");
      const medianResults = document.getElementById("medianResults");
      let noRecentCooperation = false;
      const cooperation = document.getElementById("cooperation");
      const filter = document.getElementById("filter");
      const cross = document.getElementById("cross");
      const grid = document.getElementById("grid");
      const paging = document.getElementById("paging");
      const first = document.getElementById("first");
      const second = document.getElementById("second");
      const next = document.getElementById("next");
      const common = [
        ["000000000000000000000001", "第一篇", "2026-11-04", "1,089", "52", "9"],
        ["000000000000000000000002", "第二篇", "2026-11-03", "969", "20", "2"],
        ["000000000000000000000003", "第三篇", "2026-11-01", "499", "12", "0"],
      ];
      const pair = (name, value) => '<div class="pair"><span>' + name + '</span><b>' + value + '</b></div>';
      function renderMedians(business) {
        dailyMedian.setAttribute("aria-selected", String(!business));
        cooperMedian.setAttribute("aria-selected", String(business));
        if (business && noRecentCooperation) {
          medianResults.textContent = "博主近30日内暂未与品牌合作，暂无合作笔记数据";
          return;
        }
        const labels = ["曝光中位数", "阅读中位数", "互动中位数", "外溢进店中位数"];
        const values = business ? ["60,927", "11,198", "1,023", "133"] : ["261,189", "118,577", "5,933"];
        medianResults.innerHTML = values.map((value, index) => pair(labels[index], value)).join("");
      }
      dailyMedian.onclick = () => renderMedians(false);
      cooperMedian.onclick = () => renderMedians(true);
      window.showNoRecentCooperation = () => { noRecentCooperation = true; renderMedians(true); };
      window.useDelayedCooperation = () => {
        noRecentCooperation = false;
        renderMedians(false);
        cooperMedian.onclick = () => {
          dailyMedian.setAttribute("aria-selected", "false");
          cooperMedian.setAttribute("aria-selected", "true");
          medianResults.insertAdjacentHTML("beforeend", pair("外溢进店中位数", "-"));
          setTimeout(() => renderMedians(true), 2200);
        };
      };
      window.showBothMedians = () => {
        noRecentCooperation = false;
        renderMedians(true);
        medianResults.lastElementChild.remove();
        medianResults.insertAdjacentHTML("beforeend", pair("外溢进店量中位数", "50") + pair("外溢进店人数中位数", "40"));
      };
      renderMedians(true);
      window.copies = 0;
      window.oldCopy = document.execCommand;
      window.oldWrite = navigator.clipboard?.writeText;
      function showDetail(index) {
        const [id,title,originalDate] = common[index];
        const date = window.failedCopy && !index ? "2025-11-04" : originalDate;
        const panel = document.createElement("aside");
        panel.style.height = "330px";
        panel.innerHTML = '<header><b>笔记详情</b><button><span>复制小红书笔记链接</span></button>' +
          '<button aria-label="关闭">×</button></header><h2>' + title + '</h2><p>发布于 ' + date +
          ' 17:46</p><div>本篇笔记数据</div><button class="close-invite">邀约</button>';
        const [copy, close, danger] = panel.querySelectorAll("button");
        danger.onclick = () => window.unwanted = true;
        close.onclick = () => panel.remove();
        copy.onclick = () => {
          window.copies++;
          if (window.failedCopy) return;
          const link = "https://www.xiaohongshu.com/discovery/item/" + id + "?xsec_token=fake";
          if (index && navigator.clipboard) return navigator.clipboard.writeText(link);
          setTimeout(() => {
            const el = document.createElement("textarea");
            el.value = "分享笔记 " + link;
            panel.appendChild(el);
            el.focus();
            el.select();
            document.execCommand("copy");
            el.remove();
          }, 55);
        };
        document.body.appendChild(panel);
      }
      function card([id, title, date, reads, likes, saves], overflow) {
        const attrs = id.endsWith("2") ? ' data-note-id="' + id + '"' :
          ' onclick="showDetail(' + (Number(id)-1) + ')"';
        return '<article class="note"' + attrs + '><h3 class="title">' + title + '</h3>' +
          (id.endsWith("2") ? '<div>视频笔记</div><div>含推广流量</div>' : '') +
          pair('阅读', reads) + pair('点赞', likes) + pair('收藏', saves) +
          pair('发布时间', date) + (overflow === undefined ? '' : pair('外溢进店量', overflow) +
              pair('外溢进店人数', "0")) + '</article>';
      }
      function render(page) {
        const filtered = cross.checked;
        grid.innerHTML = filtered ? card(common[1], "0") :
          common.slice(page === 1 ? 0 : 2, page === 1 ? 2 : 3).map((note) => card(note)).join("");
        (page === 1 ? second : first).removeAttribute("aria-current");
        (page === 1 ? first : second).setAttribute("aria-current", "page");
        next.disabled = page === 2;
        paging.hidden = filtered;
      }
      showNotes.onclick = () => { overview.hidden = true; notePane.hidden = false; };
      showOverview.onclick = () => { overview.hidden = false; notePane.hidden = true; };
      cooperation.onclick = () => {
        cooperation.setAttribute("aria-selected", "true");
        filter.hidden = false;
        render(1);
      };
      cross.onchange = () => {
        grid.textContent = "加载中，请稍等";
        setTimeout(() => render(1), 350);
      };
      first.onclick = () => render(1);
      next.onclick = second.onclick = () => render(2);
    </script>
    """#
}
