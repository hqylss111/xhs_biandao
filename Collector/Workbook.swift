import Foundation

enum CaptureWorkbook {
    // Every detailed row belongs to one creator and one collection pass. Never pool
    // snapshots, infer a unit for the generic median, or parse "1.2万"/"100+" as counts.
    private static let headers = [
        "博主昵称", "小红书ID", "笔记标题", "笔记ID", "笔记链接", "发布时间",
        "阅读", "点赞", "收藏", "是否跨域", "外溢进店量", "外溢进店人数", "外溢原标签",
        "推广标记", "笔记类型", "封面", "博主主页", "蒲公英链接", "采集时间", "快照ID",
        "普通列表完整", "跨域列表完整", "匹配方式", "采集状态", "质量标记",
        "量排名", "量对照数", "量对照中位数", "量相对倍数",
        "人数排名", "人数对照数", "人数对照中位数", "人数相对倍数", "匹配冲突", "链接来源",
    ]
    private static let reviewHeaders = [
        "博主昵称", "小红书ID", "核对范围", "核对原因", "笔记标题", "笔记ID", "笔记链接",
        "发布时间", "阅读", "外溢进店量", "外溢进店人数", "外溢原标签", "匹配方式",
        "蒲公英链接", "采集时间", "快照ID",
    ]
    private static let sheetNames = ["蒲公英", "全部笔记明细", "待核对"]

    private static func yesNo(_ flag: Bool?) -> String {
        guard let flag else { return "未知" }
        return flag ? "是" : "否"
    }

    private static func exact(_ raw: String?) -> Int? {
        guard let text = raw?.trimmingCharacters(in: .whitespacesAndNewlines),
              text.wholeMatch(of: /(?:[0-9]+|[0-9]{1,3}(?:[,，][0-9]{3})+)/) != nil else { return nil }
        let digits = text.filter { $0 != "," && $0 != "，" }
        // Excel retains only 15 significant digits. Store larger values as text.
        return digits.count <= 15 ? Int(digits) : nil
    }

    private static func safeLink(_ raw: String?) -> String? {
        guard let raw, let url = URL(string: raw), CaptureURL.isPlatform(url),
              url.user == nil, url.password == nil else { return nil }
        guard var parts = URLComponents(url: url, resolvingAgainstBaseURL: false) else { return nil }
        parts.query = nil
        parts.fragment = nil
        return parts.string
    }

    private struct Performance {
        let rank: Int
        var peers: Int?
        var median: Double?
        var multiple: Double?

        func cells(_ column: Int) -> [Cell] {
            var result = [Cell.number(column, rank)]
            if let peers { result.append(.number(column + 1, peers)) }
            if let median { result.append(.decimal(column + 2, median, style: 11)) }
            if let multiple { result.append(.decimal(column + 3, multiple, style: 10)) }
            return result
        }
    }

    private static func compare(_ capture: CreatorCapture, by field: KeyPath<CapturedNote, String?>) -> [Int: Performance] {
        guard capture.ordinaryComplete == true, capture.crossComplete == true else { return [:] }
        struct Sample {
            let index: Int
            let amount: Int
            let reads: Int?
            var comparable: Bool {
                guard let reads else { return false }
                return reads > 0 && amount <= reads
            }
        }
        let sorted = capture.notes.enumerated().compactMap { index, note -> Sample? in
            guard note.crossDomain == .yes, !note.matchConflict, note.matchMethod != "仅跨域列表",
                  let amount = exact(note[keyPath: field]) else { return nil }
            return Sample(index: index, amount: amount, reads: exact(note.reads))
        }.sorted { $0.amount > $1.amount }

        // Filtering the descending array preserves order, including ties. Rankings
        // use raw results. Outliers cannot enter either side of a peer comparison.
        let eligible = sorted.filter(\.comparable)
        var result = [Int: Performance]()
        var rank = 0
        for (offset, item) in sorted.enumerated() {
            if offset == 0 || sorted[offset - 1].amount != item.amount { rank = offset + 1 }
            var row = Performance(rank: rank)
            if item.comparable, let reads = item.reads {
                let peers = eligible.filter { other in
                    guard other.index != item.index, let otherReads = other.reads else { return false }
                    return (reads * 4 ... reads * 6).contains(otherReads * 5)
                }
                row.peers = peers.count
                if peers.count >= 5 {
                    let upper = peers[peers.count / 2].amount
                    let lower = peers[(peers.count - 1) / 2].amount
                    let median = Double(upper + lower) / 2
                    row.median = median
                    if median > 0 { row.multiple = Double(item.amount) / median }
                }
            }
            result[item.index] = row
        }
        return result
    }

    private struct Cell {
        let column: Int
        let xml: String
        let link: String?

        static func text(_ column: Int, _ value: String, style: Int = 0, link: String? = nil) -> Cell {
            let content = "<is><t xml:space=\"preserve\">\(escape(value))</t></is>"
            return Cell(column: column, xml: "s=\"\(style)\" t=\"inlineStr\">\(content)</c>", link: link)
        }

        static func string(_ column: Int, _ raw: String?) -> Cell? {
            guard let raw, !raw.isEmpty else { return nil }
            return text(column, raw)
        }

        static func url(_ column: Int, _ raw: String?, title: String? = nil) -> Cell? {
            guard let raw, !raw.isEmpty else { return nil }
            guard let target = safeLink(raw) else { return nil }
            return text(column, title ?? target, style: 6, link: target)
        }

        static func number(_ column: Int, _ value: Int, style: Int = 4) -> Cell {
            Cell(column: column, xml: "s=\"\(style)\"><v>\(value)</v></c>", link: nil)
        }

        static func decimal(_ column: Int, _ value: Double, style: Int) -> Cell {
            Cell(column: column, xml: "s=\"\(style)\"><v>\(value)</v></c>", link: nil)
        }

        static func metric(_ column: Int, _ raw: String?) -> Cell? {
            if let value = exact(raw) { return number(column, value) }
            return string(column, raw)
        }

        private static let calendarDate: DateFormatter = {
            let formatter = DateFormatter()
            formatter.locale = Locale(identifier: "en_US_POSIX")
            formatter.timeZone = TimeZone(secondsFromGMT: 0)
            formatter.dateFormat = "yyyy-MM-dd"
            return formatter
        }()

        static func date(_ column: Int, _ value: String?) -> Cell? {
            guard let value, !value.isEmpty else { return nil }
            guard let date = calendarDate.date(from: value), calendarDate.string(from: date) == value else {
                return text(column, value)
            }
            return number(column, Int(date.timeIntervalSince1970 / 86400) + 25569, style: 5)
        }
    }

    private static func columnName(_ index: Int) -> String {
        var number = index + 1
        var result = ""
        repeat {
            number -= 1
            result = String(UnicodeScalar(65 + number % 26)!) + result
            number /= 26
        } while number > 0
        return result
    }

    private struct Sheet {
        let widths: [Int]
        let freeze: Int
        let letters: [String]
        private(set) var rows: [String] = []
        private(set) var links: [(ref: String, url: String)] = []

        init(_ widths: [Int], labels: [String] = [], freeze: Int = 0) {
            self.widths = widths
            self.freeze = freeze
            self.letters = widths.indices.map { columnName($0) }
            if !labels.isEmpty {
                precondition(labels.count == widths.count)
                append(labels.enumerated().map { .text($0.offset, $0.element, style: 9) }, height: 26)
            }
        }

        mutating func append(_ cells: [Cell], height: Int? = nil) {
            let row = rows.count + 1
            let heightAttribute = height.map { " ht=\"\($0)\" customHeight=\"1\"" } ?? ""
            let values = cells.sorted { $0.column < $1.column }.map { cell in
                let ref = letters[cell.column] + String(row)
                // Excel caps hyperlinks per worksheet. URL text remains available.
                if let link = cell.link, links.count < 65530 { links.append((ref, link)) }
                return "<c r=\"\(ref)\" \(cell.xml)"
            }.joined()
            rows.append("<row r=\"\(row)\"\(heightAttribute)>\(values)</row>")
        }

        mutating func appendProfile(_ capture: CreatorCapture, timestamp: String) {
            let profile = capture.profile
            let cooperation = profile.cooperation
            append([])
            append((1...8).map { .text($0, $0 == 1 ? profile.name : "", style: 2) }, height: 23)
            let rows: [[Cell?]] = [
                [.text(1, "小红书 ID", style: 3), .text(2, profile.id),
                 .text(4, "日常曝光中位数", style: 3), .metric(5, profile.exposure),
                 .text(6, "合作曝光中位数", style: 3), .metric(7, cooperation?.exposure)],
                [.text(1, "小红书主页链接", style: 3), .url(2, profile.homepage, title: "打开小红书主页"),
                 .text(4, "日常阅读中位数", style: 3), .metric(5, profile.reads),
                 .text(6, "合作阅读中位数", style: 3), .metric(7, cooperation?.reads)],
                [.text(1, "蒲公英链接", style: 3), .url(2, profile.pgy, title: "打开蒲公英详情"),
                 .text(4, "日常互动中位数", style: 3), .metric(5, profile.interactions),
                 .text(6, "合作互动中位数", style: 3), .metric(7, cooperation?.interactions)],
                [.text(1, "采集用时 \(String(format: "%.1f", capture.seconds)) 秒"),
                 .text(6, "合作外溢进店量中位数", style: 3), .metric(7, cooperation?.overflowCount)],
                [.text(1, "采集时间  \(timestamp)"),
                 .text(6, "合作外溢进店人数中位数", style: 3), .metric(7, cooperation?.overflowPeople)],
                [.text(1, "快照ID  \(capture.snapshotID)"),
                 .text(6, "外溢中位数（单位未知）", style: 3), .metric(7, cooperation?.overflowUnknown)],
                [.text(1, "列表完整度    普通  \(yesNo(capture.ordinaryComplete))    跨域  \(yesNo(capture.crossComplete))"),
                 .text(6, "概览外溢原标签", style: 3), .string(7, cooperation?.overflowLabel)],
            ]
            for row in rows { append(row.compactMap { $0 }, height: 18) }
            for issue in capture.issues { append([.text(1, issue)], height: 17) }
            append([])
            let title = capture.notesUnread ? "合作笔记（未读到）" : "合作笔记（\(capture.notes.count) 条）"
            append([.text(1, title, style: 3)], height: 19)
            let labels = ["笔记标题", "发布时间", "阅读", "点赞", "收藏", "是否跨域", "外溢进店量", "外溢进店人数"]
            append(labels.enumerated().map { .text($0.offset + 1, $0.element, style: 7) }, height: 20)
            for note in capture.notes {
                let link = safeLink(note.link)
                let cells: [Cell?] = [
                    .text(1, note.title ?? note.noteID ?? "（未读到标题）", style: link == nil ? 0 : 6, link: link),
                    .date(2, note.date), .metric(3, note.reads), .metric(4, note.likes),
                    .metric(5, note.saves), .text(6, note.crossDomain.rawValue, style: 8),
                    .metric(7, note.overflowCount), .metric(8, note.overflowPeople),
                ]
                append(cells.compactMap { $0 }, height: 17)
            }
        }

        mutating func appendReview(_ capture: CreatorCapture, timestamp: String, note: CapturedNote?, reason: String) {
            let profile = capture.profile
            let cells: [Cell?] = [
                .text(0, profile.name), .text(1, profile.id), .text(2, note == nil ? "博主" : "笔记", style: 8),
                .text(3, reason, style: 12), .string(4, note?.title), .string(5, note?.noteID),
                .url(6, note?.link), .date(7, note?.date), .metric(8, note?.reads),
                .metric(9, note?.overflowCount), .metric(10, note?.overflowPeople),
                .string(11, note?.overflowLabel), .string(12, note?.matchMethod), .url(13, profile.pgy),
                .text(14, timestamp), .text(15, capture.snapshotID),
            ]
            append(cells.compactMap { $0 }, height: min(240, max(31, (reason.count / 25 + 1) * 17)))
        }

        mutating func appendDetails(_ capture: CreatorCapture, timestamp: String, review: inout Sheet) {
            let profile = capture.profile
            let counts = compare(capture, by: \.overflowCount)
            let people = compare(capture, by: \.overflowPeople)
            for (index, note) in capture.notes.enumerated() {
                let flags = note.qualityFlags.joined(separator: "；")
                if !flags.isEmpty {
                    review.appendReview(capture, timestamp: timestamp, note: note, reason: flags)
                }
                let link = note.title?.isEmpty == false ? safeLink(note.link) : nil
                let cells: [Cell?] = [
                    .text(0, profile.name), .text(1, profile.id),
                    note.title.map { .text(2, $0, style: link == nil ? 0 : 6, link: link) },
                    .string(3, note.noteID), .url(4, note.link), .date(5, note.date),
                    .metric(6, note.reads), .metric(7, note.likes), .metric(8, note.saves),
                    .text(9, note.crossDomain.rawValue, style: 8), .metric(10, note.overflowCount),
                    .metric(11, note.overflowPeople), .string(12, note.overflowLabel),
                    .text(13, note.promotion ?? "未知"), .text(14, note.contentType ?? "未知"),
                    .url(15, note.cover), .url(16, profile.homepage), .url(17, profile.pgy),
                    .text(18, timestamp), .text(19, capture.snapshotID),
                    .text(20, yesNo(capture.ordinaryComplete), style: 8),
                    .text(21, yesNo(capture.crossComplete), style: 8),
                    .text(22, note.matchMethod), .text(23, note.captureStatus),
                    flags.isEmpty ? nil : .text(24, flags, style: 12),
                    .text(33, yesNo(note.matchConflict), style: 8),
                    .string(34, note.linkSource),
                ]
                var values = cells.compactMap { $0 }
                if let count = counts[index] { values += count.cells(25) }
                if let persons = people[index] { values += persons.cells(29) }
                append(values, height: flags.isEmpty ? 20 : min(185, max(30, (flags.count / 22 + 1) * 17)))
            }
        }

        var xml: String {
            let columns = widths.enumerated().map { index, width in
                "<col min=\"\(index + 1)\" max=\"\(index + 1)\" width=\"\(width)\" customWidth=\"1\"/>"
            }.joined()
            let linkTags = links.enumerated().map { index, link in
                "<hyperlink ref=\"\(link.ref)\" r:id=\"rId\(index + 1)\"/>"
            }.joined()
            let hyperlinks = links.isEmpty ? "" : "<hyperlinks>\(linkTags)</hyperlinks>"
            let extent = "A1:\(letters.last!)\(rows.count)"
            let pane = freeze > 0 ?
                "<pane xSplit=\"\(freeze)\" ySplit=\"1\" topLeftCell=\"\(letters[freeze])2\" activePane=\"bottomRight\" state=\"frozen\"/>" : ""
            let filter = freeze > 0 ? "<autoFilter ref=\"\(extent)\"/>" : ""
            return """
              \(header)
              <worksheet xmlns="\(sheetNS)" xmlns:r="\(officeNS)">
              <sheetPr><pageSetUpPr fitToPage="1"/></sheetPr>
              <dimension ref="\(extent)"/>
              <sheetViews><sheetView showGridLines="0" workbookViewId="0">\(pane)</sheetView></sheetViews>
              <sheetFormatPr defaultRowHeight="15"/><cols>\(columns)</cols>
              <sheetData>\(rows.joined())</sheetData>\(filter)\(hyperlinks)
              <pageMargins left="0.25" right="0.25" top="0.25" bottom="0.25" header="0.1" footer="0.1"/>
              <pageSetup orientation="landscape" fitToWidth="1" fitToHeight="0"/>
              </worksheet>
              """
        }

        var relationshipXML: String {
            let values = links.enumerated().map { index, link in
                relationship("rId\(index + 1)", "hyperlink", link.url, external: true)
            }.joined()
            return relationships(values)
        }
    }

    static func write(_ captures: [CreatorCapture], to output: URL, summary: [String] = []) throws {
        var sheet = Sheet([2, 43, 22, 14, 20, 14, 28, 19, 19])
        var details = Sheet([19, 19, 42, 30, 32, 17, 13, 12, 12, 15, 16, 18, 31, 17, 16, 30, 32,
                             32, 31, 42, 18, 18, 18, 16, 52, 12, 14, 19, 16, 14, 16, 21, 18, 15, 23],
                            labels: headers, freeze: 3)
        var review = Sheet([19, 19, 14, 59, 41, 31, 31, 17, 14, 16, 18, 32, 18, 32, 31, 42],
                           labels: reviewHeaders, freeze: 2)
        let formatter = ISO8601DateFormatter()
        formatter.timeZone = TimeZone(identifier: "Asia/Shanghai")
        sheet.append([])
        sheet.append((1...8).map { .text($0, $0 == 1 ? "蒲公英采集结果" : "", style: 1) }, height: 25)
        let creators = Set(captures.map { $0.profile.id }).count
        let total = captures.reduce(0) { $0 + $1.notes.count }
        sheet.append([.text(1, "\(creators) 位博主　\(captures.count) 次采集　\(total) 条笔记记录　｜　「全部笔记明细」可筛选，「待核对」列出采集问题。", style: 3)], height: 22)
        let guide = [
            "空白表示缺失或不适用。零保留为数值。推广标记未知时无法确定是否含推广。原始简写、区间和占位符按文本保留。",
            "排名按同一博主、同一快照、同一外溢单位降序计算，允许并列。仅使用两个列表均完整、已匹配且无冲突的跨域笔记和精确数值。",
            "相近阅读对照取该笔记阅读量的 80% 至 120%，不含自身。双方均须有正阅读。外溢值大于阅读时保留原始排名，该单位不参与对照。",
            "对照至少 5 条才显示中位数。相对倍数为本条数值除以对照中位数，中位数为零时倍数留空。倍数仅描述本次样本，未控制推广或发布时间。",
        ]
        for line in guide + summary { sheet.append([.text(1, line)], height: 18) }
        for capture in captures {
            let timestamp = formatter.string(from: capture.finishedAt)
            sheet.appendProfile(capture, timestamp: timestamp)
            for issue in capture.issues where !issue.contains("详见导出表「待核对」") {
                review.appendReview(capture, timestamp: timestamp, note: nil, reason: issue)
            }
            if !capture.completeLists {
                review.appendReview(capture, timestamp: timestamp, note: nil, reason: "列表完整度未确认，暂停排名及对照。普通 \(yesNo(capture.ordinaryComplete))，跨域 \(yesNo(capture.crossComplete))。")
            }
            details.appendDetails(capture, timestamp: timestamp, review: &review)
        }

        let manager = FileManager.default
        let staging = manager.temporaryDirectory.appendingPathComponent("pgy-" + UUID().uuidString, isDirectory: true)
        try manager.createDirectory(at: staging, withIntermediateDirectories: false)
        defer { try? manager.removeItem(at: staging) }
        func writePart(_ name: String, _ xml: String) throws {
            let file = staging.appendingPathComponent(name)
            try manager.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
            try Data(xml.utf8).write(to: file)
        }
        try writePart("[Content_Types].xml", contentTypes)
        try writePart("_rels/.rels", relationships(relationship("rId1", "officeDocument", "xl/workbook.xml")))
        try writePart("xl/workbook.xml", workbook)
        let sheets = [sheet, details, review]
        let targets = sheets.indices.map { index in
            relationship("rId\(index + 1)", "worksheet", "worksheets/sheet\(index + 1).xml")
        }.joined()
        try writePart("xl/_rels/workbook.xml.rels", relationships(targets + relationship("rId4", "styles", "styles.xml")))
        try writePart("xl/styles.xml", styles)
        for (index, item) in sheets.enumerated() {
            let filename = "sheet\(index + 1).xml"
            try writePart("xl/worksheets/" + filename, item.xml)
            if !item.links.isEmpty { try writePart("xl/worksheets/_rels/" + filename + ".rels", item.relationshipXML) }
        }

        let archive = staging.appendingPathComponent("result.xlsx")
        let zip = Process()
        zip.executableURL = URL(fileURLWithPath: "/usr/bin/zip")
        zip.currentDirectoryURL = staging
        zip.arguments = ["-q", "-r", archive.lastPathComponent, "[Content_Types].xml", "_rels", "xl"]
        try zip.run()
        zip.waitUntilExit()
        guard zip.terminationStatus == 0 else {
            throw CocoaError(.fileWriteUnknown, userInfo: [NSLocalizedDescriptionKey: "无法生成 Excel 文件。"])
        }
        try Data(contentsOf: archive).write(to: output, options: .atomic)
    }

    private static func escape(_ value: String) -> String {
        let valid = value.unicodeScalars.filter { ($0.value >= 32 && $0.value != 65534 && $0.value != 65535) || [9, 10, 13].contains($0.value) }
        return String(String.UnicodeScalarView(valid))
            .replacingOccurrences(of: "&", with: "&amp;")
            .replacingOccurrences(of: "<", with: "&lt;")
            .replacingOccurrences(of: ">", with: "&gt;")
            .replacingOccurrences(of: "\"", with: "&quot;")
    }

    private static let header = "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>"
    private static let sheetNS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    private static let officeNS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

    private static func relationships(_ values: String) -> String {
        header + "<Relationships xmlns=\"http://schemas.openxmlformats.org/package/2006/relationships\">\(values)</Relationships>"
    }

    private static func relationship(_ id: String, _ type: String, _ target: String, external: Bool = false) -> String {
        let mode = external ? " TargetMode=\"External\"" : ""
        return "<Relationship Id=\"\(id)\" Type=\"\(officeNS)/\(type)\" Target=\"\(escape(target))\"\(mode)/>"
    }

    private static let contentTypes = """
        \(header)
        <Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
        <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
        <Default Extension="xml" ContentType="application/xml"/>
        <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
        <Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
        <Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
        <Override PartName="/xl/worksheets/sheet3.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
        <Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>
        </Types>
        """

    private static let tabs = sheetNames.enumerated().map { index, name in
        "<sheet name=\"\(escape(name))\" sheetId=\"\(index + 1)\" r:id=\"rId\(index + 1)\"/>"
    }.joined()

    private static let workbook = """
        \(header)
        <workbook xmlns="\(sheetNS)" xmlns:r="\(officeNS)">
        <bookViews><workbookView activeTab="0"/></bookViews>
        <sheets>\(tabs)</sheets>
        </workbook>
        """

    private static let styles = """
        \(header)
        <styleSheet xmlns="\(sheetNS)">
        <numFmts count="3"><numFmt numFmtId="165" formatCode="0.00&quot;×&quot;"/><numFmt numFmtId="166" formatCode="#,##0.0"/><numFmt numFmtId="164" formatCode="yyyy-mm-dd"/></numFmts>
        <fonts count="5">
        <font><sz val="10"/><color rgb="FF24313D"/><name val="Helvetica Neue"/></font>
        <font><b/><sz val="10"/><color rgb="FF233B50"/><name val="Helvetica Neue"/></font>
        <font><b/><sz val="14"/><color rgb="FF233B50"/><name val="Helvetica Neue"/></font>
        <font><u/><sz val="10"/><color rgb="FF225A94"/><name val="Helvetica Neue"/></font>
        <font><b/><sz val="10"/><color rgb="FFFFFFFF"/><name val="Helvetica Neue"/></font>
        </fonts>
        <fills count="6">
        <fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>
        <fill><patternFill patternType="solid"><fgColor rgb="FFEAF1F6"/><bgColor indexed="64"/></patternFill></fill>
        <fill><patternFill patternType="solid"><fgColor rgb="FFF2F2F2"/><bgColor indexed="64"/></patternFill></fill>
        <fill><patternFill patternType="solid"><fgColor rgb="FF235364"/><bgColor indexed="64"/></patternFill></fill>
        <fill><patternFill patternType="solid"><fgColor rgb="FFFFF1D9"/><bgColor indexed="64"/></patternFill></fill>
        </fills>
        <borders count="2">
        <border><left/><right/><top/><bottom/><diagonal/></border>
        <border><left/><right/><top/><bottom style="thin"><color rgb="FFA7BAEA"/></bottom><diagonal/></border>
        </borders>
        <cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
        <cellXfs count="13">
        <xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="center"/></xf>
        <xf numFmtId="0" fontId="2" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1" applyAlignment="1"><alignment vertical="center"/></xf>
        <xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment vertical="center"/></xf>
        <xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1" applyAlignment="1"><alignment vertical="center"/></xf>
        <xf numFmtId="3" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyAlignment="1"><alignment horizontal="right" vertical="center"/></xf>
        <xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>
        <xf numFmtId="0" fontId="3" fillId="0" borderId="0" xfId="0" applyFont="1" applyAlignment="1"><alignment vertical="center"/></xf>
        <xf numFmtId="0" fontId="1" fillId="3" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>
        <xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>
        <xf numFmtId="0" fontId="4" fillId="4" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>
        <xf numFmtId="165" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyNumberFormat="1" applyAlignment="1"><alignment horizontal="right" vertical="center"/></xf>
        <xf numFmtId="166" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyAlignment="1"><alignment horizontal="right" vertical="center"/></xf>
        <xf numFmtId="0" fontId="0" fillId="5" borderId="0" xfId="0" applyFill="1" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf>
        </cellXfs>
        <cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
        </styleSheet>
        """
}
