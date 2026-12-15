import Foundation

struct CooperationMedians: Codable {
    let exposure: String?
    let reads: String?
    let interactions: String?
    var verified: Bool? = nil
    var overflowLabel: String? = nil
    var overflowCount: String? = nil
    var overflowPeople: String? = nil
    var overflowUnknown: String? = nil
    var explicitlyEmpty: Bool? = nil

    var rawOverflow: [String?] { [overflowCount, overflowPeople, overflowUnknown] }
    var complete: Bool {
        explicitlyEmpty == true || ([exposure, reads, interactions].allSatisfy { metricValue($0) != nil } &&
            rawOverflow.contains { metricValue($0) != nil })
    }
}

struct CreatorProfile: Codable {
    let name: String
    let id: String
    var homepage: String?
    let pgy: String
    let exposure: String?
    let reads: String?
    let interactions: String?
    var cooperation: CooperationMedians? = nil

    var copiedDailyMedians: Bool {
        guard let cooperation, cooperation.verified != true, !cooperation.rawOverflow.contains(where: { metricValue($0) != nil }) else {
            return false
        }
        func comparable(_ raw: String?) -> String? {
            metricValue(raw)?.replacingOccurrences(of: ",", with: "")
                             .replacingOccurrences(of: "，", with: "")
        }
        let original = [exposure, reads, interactions].map(comparable)
        return original.allSatisfy { $0 != nil } &&
            original == [cooperation.exposure, cooperation.reads, cooperation.interactions].map(comparable)
    }

    var hasCompleteCooperation: Bool {
        guard let cooperation, !copiedDailyMedians else { return false }
        return cooperation.complete
    }
}

struct NoteObservation: Codable {
    let id: String?
    let link: String?
    let cover: String?
    let date: String?
    let title: String?
    let reads: String?
    let likes: String?
    let saves: String?
    var overflowLabel: String? = nil
    var overflowCount: String? = nil
    var overflowPeople: String? = nil
    var contentType: String? = nil
    var promotion: String? = nil
    var idConflict: Bool? = nil
    var linkSource: String? = nil
}

struct NoteScan: Codable {
    let notes: [NoteObservation]
    let complete: Bool
    let warnings: [String]

    static func failed(_ message: String) -> NoteScan {
        NoteScan(notes: [], complete: false, warnings: [message])
    }
}

enum CrossDomain: String, Codable {
    case yes = "是"
    case no = "否"
    case unverified = "待核实"
}

// Only exact counts can be compared. Preserve abbreviated and bounded displays verbatim.
private func exactMetric(_ raw: String?) -> Int? {
    guard let raw = metricValue(raw),
          raw.wholeMatch(of: /(?:[0-9]+|[0-9]{1,3}(?:[,，][0-9]{3})+)/) != nil else { return nil }
    return Int(raw.replacingOccurrences(of: ",", with: "").replacingOccurrences(of: "，", with: ""))
}

struct CapturedNote: Codable {
    var noteID: String?
    let title: String?
    let date: String?
    var link: String?
    var linkSource: String? = nil
    let cover: String?
    let contentType: String?
    let promotion: String?
    let reads: String?
    let likes: String?
    let saves: String?
    let crossDomain: CrossDomain
    let overflowLabel: String?
    let overflowCount: String?
    let overflowPeople: String?
    let matchMethod: String
    let matchConflict: Bool
    let captureStatus: String
    var qualityFlags: [String]

    init(_ normal: NoteObservation, cross: NoteObservation? = nil, status: CrossDomain,
         method: String, conflict: Bool = false) {
        let conflicted = conflict || normal.idConflict == true || cross?.idConflict == true
        let id = (normal.id ?? cross?.id)?.lowercased()
        noteID = id?.wholeMatch(of: /[a-f0-9]{24}/) != nil ? id : nil
        title = normal.title ?? cross?.title
        date = normal.date ?? cross?.date
        link = conflicted ? nil : noteID.map { "https://www.xiaohongshu.com/explore/" + $0 }
        linkSource = link == nil ? nil : (normal.linkSource ?? cross?.linkSource ?? "列表卡片")
        cover = normal.cover ?? cross?.cover
        contentType = normal.contentType ?? cross?.contentType
        promotion = normal.promotion ?? cross?.promotion
        reads = normal.reads ?? cross?.reads
        likes = normal.likes ?? cross?.likes
        saves = normal.saves ?? cross?.saves
        crossDomain = status
        overflowLabel = cross?.overflowLabel
        overflowCount = cross?.overflowCount
        overflowPeople = cross?.overflowPeople
        matchMethod = method
        matchConflict = conflicted
        var flags: [String] = []
        if noteID == nil { flags.append("缺笔记ID") }
        if matchConflict { flags.append("身份信息冲突或重复") }
        if method == "仅跨域列表" { flags.append("未能关联普通列表") }
        if method == "日期+标题" || method == "日期+封面" { flags.append("按\(method)关联，建议复核") }
        if status == .unverified { flags.append("跨域状态未确认") }
        let values = [("外溢进店量", overflowCount), ("外溢进店人数", overflowPeople)]
        let hasMetric = values.contains { metricValue($0.1) != nil }
        let incomplete = [title, date, reads, likes, saves].contains { metricValue($0) == nil }
        if incomplete { flags.append("普通字段缺失") }
        var partial = incomplete
        if status == .yes && !hasMetric { flags.append("未读到外溢数值") }
        if let labels = overflowLabel {
            for (label, raw) in values where labels.contains(label) && metricValue(raw) == nil {
                partial = true
                flags.append("\(label)缺值")
            }
        }
        if let n = exactMetric(reads), n == 0 { flags.append("阅读为零") }
        if metricValue(reads) != nil && exactMetric(reads) == nil { flags.append("阅读非精确整数") }
        for (label, raw) in values where metricValue(raw) != nil {
            guard let value = exactMetric(raw) else {
                flags.append("\(label)非精确整数")
                continue
            }
            if let n = exactMetric(reads), value > n { flags.append("\(label)大于阅读，核对口径") }
        }
        if matchConflict || status == .unverified || method == "仅跨域列表" { captureStatus = "待核实" }
        else if status == .no { captureStatus = "非跨域" }
        else if !hasMetric { captureStatus = "未展示" }
        else { captureStatus = partial ? "部分缺失" : "已采集" }
        qualityFlags = flags
    }
}

struct CreatorCapture: Codable, Identifiable {
    var profile: CreatorProfile
    var notes: [CapturedNote]
    var warnings: [String]
    let finishedAt: Date
    var seconds: Double
    var ordinaryComplete: Bool? = nil
    var crossComplete: Bool? = nil
    var snapshotID: String = UUID().uuidString

    var completeLists: Bool { ordinaryComplete == true && crossComplete == true }
    var linkedCount: Int { notes.filter { $0.link != nil && !$0.matchConflict }.count }
    var flaggedCount: Int { notes.filter { !$0.qualityFlags.isEmpty }.count }

    var id: String { profile.id }
    var notesUnread: Bool {
        notes.isEmpty && warnings.contains { $0.hasPrefix("合作笔记：") }
    }

    var noteCountLabel: String {
        notesUnread ? "合作笔记未读到" : "\(notes.count) 条合作笔记"
    }

    var issues: [String] {
        var result = warnings
        if profile.homepage == nil { result.append("小红书主页链接待补") }
        if let metrics = profile.cooperation {
            if !metrics.complete {
                result.append("部分合作笔记中位数未读取到。")
            }
        } else {
            result.append("合作笔记中位数未读取到。")
        }
        if profile.cooperation?.overflowUnknown != nil { result.append("概览外溢中位数未标明量或人数，已单列。") }
        if flaggedCount > 0 { result.append("\(flaggedCount) 条笔记有质量提示，详见导出表「待核对」。") }
        return result
    }
}

// V2 keeps the latest list separately. An append never rewrites an earlier observation.
struct SnapshotStore {
    let directory: URL

    func append(_ capture: CreatorCapture) throws {
        guard UUID(uuidString: capture.snapshotID) != nil else { throw CocoaError(.fileWriteInvalidFileName) }
        let folder = directory.appendingPathComponent(Data(capture.id.utf8).map { String(format: "%02x", $0) }.joined(),
                                                        isDirectory: true)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        let destination = folder.appendingPathComponent(capture.snapshotID + ".json")
        let data = try JSONEncoder().encode(capture)
        if FileManager.default.fileExists(atPath: destination.path) { throw CocoaError(.fileWriteFileExists) }
        try data.write(to: destination, options: .atomic)
    }

    func history(for id: String) throws -> [CreatorCapture] {
        let folder = directory.appendingPathComponent(Data(id.utf8).map { String(format: "%02x", $0) }.joined(),
                                                       isDirectory: true)
        guard FileManager.default.fileExists(atPath: folder.path) else { return [] }
        let files = try FileManager.default.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil,
                                                                options: .skipsHiddenFiles)
        return try files.filter { $0.pathExtension == "json" }.map {
            let record = try JSONDecoder().decode(CreatorCapture.self, from: Data(contentsOf: $0))
            guard record.id == id, record.snapshotID == $0.deletingPathExtension().lastPathComponent else {
                throw CocoaError(.fileReadCorruptFile)
            }
            return record
        }.sorted { $0.finishedAt < $1.finishedAt }
    }
}

enum CaptureMatcher {
    private static func identified(_ note: NoteObservation) -> Bool {
        note.id != nil || (note.date != nil && (note.title != nil || note.cover != nil))
    }

    private static func dated(_ note: NoteObservation, _ value: String?) -> String? {
        guard let date = note.date, let value, !value.isEmpty else { return nil }
        return date + "\n" + value
    }

    static func merge(
        profile: CreatorProfile,
        ordinary: NoteScan,
        crossDomain: NoteScan,
        startedAt: Date
    ) -> CreatorCapture {
        let primary = ordinary.notes
        let cross = crossDomain.notes
        var matches: [Int: (Int, String)] = [:]
        var assignedCross = Set<Int>()
        let keys: [(String, (NoteObservation) -> String?)] = [
            ("笔记ID", { $0.id }),
            ("日期+封面", { dated($0, $0.cover) }),
            ("日期+标题", { dated($0, $0.title) }),
        ]
        var badPrimary = Set(primary.indices.filter { primary[$0].idConflict == true })
        var badCross = Set(cross.indices.filter { cross[$0].idConflict == true })
        for (method, key) in keys {
            func group(_ notes: [NoteObservation]) -> [String: [Int]] {
                var byKey: [String: [Int]] = [:]
                for index in notes.indices {
                    if let value = key(notes[index]) { byKey[value, default: []].append(index) }
                }
                return byKey
            }
            let crossKeys = group(cross)
            let normalKeys = group(primary)
            if method == "笔记ID" {
                for indices in normalKeys.values where indices.count > 1 { badPrimary.formUnion(indices) }
                for indices in crossKeys.values where indices.count > 1 { badCross.formUnion(indices) }
            }
            for (value, normalIndices) in normalKeys {
                guard normalIndices.count == 1, let crossIndices = crossKeys[value], crossIndices.count == 1 else {
                    continue
                }
                let a = normalIndices[0]
                let b = crossIndices[0]
                guard matches[a] == nil, !assignedCross.contains(b),
                      !badPrimary.contains(a), !badCross.contains(b) else { continue }
                let first = primary[a], second = cross[b]
                func differ(_ x: String?, _ y: String?) -> Bool {
                    guard let x, let y else { return false }
                    return x != y
                }
                if differ(first.id, second.id) || differ(first.date, second.date) ||
                    differ(first.contentType, second.contentType) ||
                    (method == "日期+标题" && differ(first.cover, second.cover)) ||
                    (method == "日期+封面" && differ(first.title, second.title)) {
                    badPrimary.insert(a)
                    badCross.insert(b)
                    continue
                }
                matches[a] = (b, method)
                assignedCross.insert(b)
            }
        }

        let unmatchedCross = cross.indices.filter { !assignedCross.contains($0) }
        let bothListsComplete = ordinary.complete && crossDomain.complete && unmatchedCross.isEmpty
        var rows = primary.indices.map { index -> CapturedNote in
            let note = primary[index]
            if let (other, method) = matches[index] {
                return CapturedNote(note, cross: cross[other], status: .yes, method: method)
            }
            let no = bothListsComplete && identified(note) && !badPrimary.contains(index)
            return CapturedNote(note, status: no ? .no : .unverified, method: "仅普通列表",
                                conflict: badPrimary.contains(index))
        }
        rows.append(contentsOf: unmatchedCross.map {
            CapturedNote(cross[$0], cross: cross[$0], status: .yes, method: "仅跨域列表",
                         conflict: badCross.contains($0))
        })

        var warnings = ordinary.warnings.map { "合作笔记：" + $0 }
        warnings.append(contentsOf: crossDomain.warnings.map { "跨域笔记：" + $0 })
        if !unmatchedCross.isEmpty {
            warnings.append("有 \(unmatchedCross.count) 条跨域笔记未能与普通列表唯一匹配，请核对。")
        }
        if rows.contains(where: { $0.crossDomain == .unverified }) {
            warnings.append("部分笔记的跨域状态待核实。")
        }
        if rows.contains(where: { $0.crossDomain == .yes && metricValue($0.overflowCount) == nil &&
                                   metricValue($0.overflowPeople) == nil }) {
            warnings.append("部分跨域笔记的外溢指标未读取到。")
        }
        if [profile.exposure, profile.reads, profile.interactions].contains(where: { metricValue($0) == nil }) {
            warnings.append("部分日常笔记中位数未读取到。")
        }
        let finishedAt = Date()
        return CreatorCapture(profile: profile, notes: rows, warnings: warnings, finishedAt: finishedAt,
                              seconds: max(0, finishedAt.timeIntervalSince(startedAt)),
                              ordinaryComplete: ordinary.complete, crossComplete: crossDomain.complete)
    }
}

func metricValue(_ raw: String?) -> String? {
    guard let value = raw?.trimmingCharacters(in: .whitespacesAndNewlines), !value.isEmpty,
          !["-", "--", "---", "—", "——", "–", "暂无", "暂无数据", "未公开", "不可见"].contains(value) else {
        return nil
    }
    return value
}

enum CaptureURL {
    static let square = URL(string: "https://pgy.xiaohongshu.com/solar/pre-trade/note/kol")!

    static func isSquare(_ url: URL?) -> Bool {
        url?.scheme == square.scheme && url?.host == square.host && url?.path == square.path
    }

    static func isDetail(_ url: URL?) -> Bool {
        guard let url, url.scheme == "https", url.host == "pgy.xiaohongshu.com" else { return false }
        let parts = url.path.split(separator: "/")
        return parts.count == 4 && parts.prefix(3).map(String.init) == ["solar", "pre-trade", "blogger-detail"]
    }

    static func isHomepage(_ url: URL) -> Bool {
        guard url.scheme == "https", let host = url.host else { return false }
        if host == "xhslink.com" || host.hasSuffix(".xhslink.com") { return true }
        return (host == "xiaohongshu.com" || host.hasSuffix(".xiaohongshu.com")) &&
            url.path.hasPrefix("/user/profile/") && url.pathComponents.count >= 4
    }

    static func isPlatform(_ url: URL) -> Bool {
        guard url.scheme == "https", let host = url.host else { return false }
        return host == "xiaohongshu.com" || host.hasSuffix(".xiaohongshu.com") ||
               host == "xhslink.com" || host.hasSuffix(".xhslink.com")
    }

    static func homepage(in input: String) -> String? {
        let matches = input.matches(of: /https:\/\/[^\s，；]+/)
        for match in matches {
            guard var parts = URLComponents(string: String(match.output)), parts.user == nil,
                  parts.password == nil, let url = parts.url, isHomepage(url) else { continue }
            parts.query = nil
            parts.fragment = nil
            return parts.string
        }
        return nil
    }
}

struct CreatorSearchPage: Decodable {
    let names: [String]
    let total: Int?
    let signature: String
    let number: Int
    let hasNext: Bool
    let endConfirmed: Bool

    var arguments: [String: Any] { ["signature": signature, "number": number] }
}
