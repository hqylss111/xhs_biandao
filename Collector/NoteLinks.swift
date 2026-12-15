import Foundation
import WebKit

struct ProfileNote: Codable, Hashable {
    let id: String
    let title: String
    let date: String
}

extension CreatorCapture {
    var profileUID: String? {
        let candidates = [profile.homepage, profile.pgy].compactMap { raw -> String? in
            guard let raw, let url = URL(string: raw), url.scheme == "https",
                  url.user == nil, url.password == nil, url.port == nil else { return nil }
            let id = url.lastPathComponent.lowercased()
            let homepage = ["www.xiaohongshu.com", "xiaohongshu.com"].contains(url.host ?? "") &&
                url.deletingLastPathComponent().path == "/user/profile"
            guard homepage || CaptureURL.isDetail(url), id.wholeMatch(of: /[0-9a-f]{24}/) != nil else { return nil }
            return id
        }
        return Set(candidates).count == 1 ? candidates.first : nil
    }

    // Both sides must identify exactly one note for the same author, day and full title.
    // Do not resolve a conflict or repurpose an ID already assigned on the list.
    mutating func fillLinks(uid: String, from catalogue: [ProfileNote]) {
        guard uid == profileUID else { return }
        func key(_ title: String?, _ day: String?) -> String? {
            guard let title, let day else { return nil }
            let name = title.precomposedStringWithCompatibilityMapping
                .split(whereSeparator: { $0.isWhitespace }).joined(separator: " ")
            guard !["", "-", "—", "(未读到标题)", "无标题"].contains(name),
                  !name.hasSuffix(".."), !name.hasSuffix("⋯"),
                  day.wholeMatch(of: /[0-9]{4}-[0-9]{1,2}-[0-9]{1,2}/) != nil else { return nil }
            return day.split(separator: "-").compactMap { Int($0) }.description + "\n" + name
        }
        let rows = Dictionary(grouping: notes.indices, by: { key(notes[$0].title, notes[$0].date) })
        let matches = Dictionary(grouping: catalogue, by: { key($0.title, $0.date) })
        let identities = Dictionary(grouping: catalogue, by: \.id)
        var used = Set(notes.compactMap(\.noteID))
        for (label, indices) in rows {
            guard let label, indices.count == 1, let i = indices.first,
                  notes[i].noteID == nil, notes[i].link == nil, !notes[i].matchConflict,
                  let candidates = matches[label], candidates.count == 1, let id = candidates.first?.id,
                  id.wholeMatch(of: /[0-9a-f]{24}/) != nil, identities[id]?.count == 1,
                  used.insert(id).inserted else { continue }
            notes[i].noteID = id
            notes[i].link = "https://www.xiaohongshu.com/explore/" + id
            notes[i].linkSource = "主页日期与标题"
            notes[i].qualityFlags.removeAll { $0 == "缺笔记ID" }
        }
    }
}

@MainActor
enum ProfileReader {
    private struct Page: Decodable {
        let notes: [ProfileNote]
        let end: Bool
        let blocked: Bool
    }

    static func fetch(uid: String, cancelled: () -> Bool, progress: (Int) -> Void) async throws -> [ProfileNote] {
        guard uid.wholeMatch(of: /[0-9a-f]{24}/) != nil,
              let url = URL(string: "https://www.xiaohongshu.com/user/profile/" + uid),
              let file = Bundle.main.url(forResource: "ProfileNotes", withExtension: "js") else {
            throw StudioError("缺少有效的博主主页或补链组件。")
        }
        let script = try String(contentsOf: file, encoding: .utf8)
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .default()
        let view = WKWebView(frame: CGRect(x: 0, y: 0, width: 1150, height: 830), configuration: configuration)
        view.load(URLRequest(url: url, timeoutInterval: 20))
        defer { view.stopLoading() }
        var found = Set<ProfileNote>()
        var unchanged = 0
        for tick in 0..<60 {
            if cancelled() { throw CancellationError() }
            try await Task.sleep(nanoseconds: tick == 0 ? 500_000_000 : 1_200_000_000)
            if cancelled() { throw CancellationError() }
            guard let current = view.url, current.host == url.host, current.scheme == "https",
                  current.path == url.path else {
                if tick < 10 && view.isLoading { continue }
                throw StudioError("主页未能打开，请点「小红书登录」检查登录或验证状态。")
            }
            let result = try await view.callAsyncJavaScript("return (\(script))(uid);",
                                                            arguments: ["uid":uid], in: nil, contentWorld: .page)
            guard let result, JSONSerialization.isValidJSONObject(result) else {
                throw StudioError("未能读取小红书主页。")
            }
            let page = try JSONDecoder().decode(Page.self, from: JSONSerialization.data(withJSONObject: result))
            if page.blocked { throw StudioError("小红书要求登录或验证，请点「小红书登录」处理后再试。") }
            let count = found.count
            found.formUnion(page.notes)
            progress(found.count)
            unchanged = found.count == count ? unchanged + 1 : 0
            if page.end && !found.isEmpty || unchanged >= (found.isEmpty ? 10 : 5) || found.count >= 1200 { break }
        }
        guard !found.isEmpty else {
            throw StudioError("未读到公开笔记，请先检查小红书登录和主页是否可见。")
        }
        return Array(found)
    }
}
