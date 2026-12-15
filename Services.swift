import Foundation

typealias Object = [String: Any]
struct StudioError: LocalizedError {
    let message: String
    init(_ message: String) { self.message = message }
    var errorDescription: String? { message }
}

enum Services {
    static let files = FileManager.default
    static var support: URL {
        files.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("BiandaoStudio")
    }
    static var workspace: URL {
        if let path = UserDefaults.standard.string(forKey: "libraryRoot") {
            return URL(fileURLWithPath: path, isDirectory: true)
        }
        let parent = Bundle.main.bundleURL.deletingLastPathComponent()
        let candidate = parent.deletingLastPathComponent()
        if parent.lastPathComponent == "交付" &&
            ["outputs/随手PO知识库V2", "交付/蒲公英商业知识库V3", "交付/个人创作库V4"]
            .contains(where: { files.fileExists(atPath: candidate.appendingPathComponent($0).path) }) {
            return candidate
        }
        return support.appendingPathComponent("知识库")
    }

    // Only scan declarative, installed XHS skills. No code in the skills folder is executed.
    static func skills() -> [String: URL] {
        var list: [String: URL] = [:]
        for path in [".codex/skills", ".agents/skills"] {
            let dir = files.homeDirectoryForCurrentUser.appendingPathComponent(path)
            for name in (try? files.contentsOfDirectory(atPath: dir.path)) ?? [] {
                guard name.range(of: "^xhs-[a-z0-9-]+$", options: .regularExpression) != nil else { continue }
                let url = dir.appendingPathComponent(name + "/SKILL.md")
                if files.isReadableFile(atPath: url.path) && list[name] == nil { list[name] = url }
            }
        }
        return list
    }

    static func python(_ name: String, args: [String], input: Data? = nil) async throws -> Object {
        guard let url = Bundle.main.url(forResource: name, withExtension: "py") else {
            throw StudioError("应用缺少本地处理组件，请重新构建。")
        }
        return try await Task.detached(priority: .userInitiated) {
            let job = Process(), out = Pipe(), stdin = Pipe()
            job.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
            job.arguments = ["-I", "-B", url.path] + args
            job.standardOutput = out
            if name == "backfill" {
                job.standardError = FileHandle.nullDevice
            } else {
                job.standardError = out
            }
            job.standardInput = stdin
            try job.run()
            if let input { try stdin.fileHandleForWriting.write(contentsOf: input) }
            try stdin.fileHandleForWriting.close()
            let raw = out.fileHandleForReading.readDataToEndOfFile()
            job.waitUntilExit()
            let answer = try? JSONSerialization.jsonObject(with: raw) as? Object
            guard job.terminationStatus == 0, let answer else {
                if name == "backfill" {
                    throw StudioError(answer?["error"] as? String ?? "无法完成补链，请检查采集表和系统 Python 3。")
                }
                let message = String(decoding: raw.suffix(600), as: UTF8.self)
                throw StudioError(message.isEmpty ? "无法运行本地组件。请检查系统 Python 3 和开发者命令行工具。" : message)
            }
            if let message = answer["error"] as? String { throw StudioError(message) }
            return answer
        }.value
    }

    static func store(_ action: String, payload: Object, root: URL) async throws -> Any {
        guard ["load", "draft", "experience", "review", "check", "connect", "status", "pull", "push"].contains(action) else {
            throw StudioError("无法识别的工作台操作。")
        }
        if action == "check" {
            return try await python("brief_check", args: [], input: JSONSerialization.data(withJSONObject: payload))
        }
        let request = try JSONSerialization.data(withJSONObject: ["action": action, "payload": payload] as Object)
        guard let value = try await python("cloud", args: [root.path], input: request)["result"] else {
            throw StudioError("未能读取本地数据。")
        }
        if action == "load", var result = value as? Object {
            result["root"] = root.path
            result["skills"] = skills().keys.sorted()
            return result
        }
        return value
    }
}
