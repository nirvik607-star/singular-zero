// Standalone observer, macOS 13+. Never asks for Accessibility or Screen Recording.
// With --running-apps only, count regular apps and mark the front one. No names,
// titles, bundle identifiers, PIDs, screen contents or desktop events leave here.
import AppKit
import Foundation

struct Row: Encodable {
    let n: Int
    let role = "application"
    let label: String
    let front: Bool
    let x = 0
    let y: Int
    let w = 240
    let h = 24
    let secure = false
    let enabled = false
}
struct Snapshot: Encodable {
    let table = "mac-inventory"
    let frame_seq = 1
    let frame: [Int]
    let elements: [Row]
}

let args = Array(CommandLine.arguments.dropFirst())
let flags: [Bool]
if args == ["--fixture"] {
    flags = [false, true, false]
} else if args == ["--running-apps"] {
    let workspace = NSWorkspace.shared
    let current = workspace.frontmostApplication?.processIdentifier
    flags = workspace.runningApplications.filter { $0.activationPolicy == .regular }
        .prefix(150).map { $0.processIdentifier == current }
} else {
    FileHandle.standardError.write(Data("Choose --fixture or --running-apps\n".utf8))
    exit(2)
}
// These are virtual rows, never pixel targets.
let rows = flags.enumerated().map { index, active in
    Row(n: index + 1, label: "Application \(index + 1)", front: active, y: index * 24)
}
let snapshot = Snapshot(frame: [240, max(1, rows.count * 24)], elements: rows)
let encoder = JSONEncoder()
encoder.outputFormatting = [.sortedKeys]
FileHandle.standardOutput.write(try encoder.encode(snapshot))
