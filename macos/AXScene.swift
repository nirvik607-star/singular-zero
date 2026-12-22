// Read-only raw scene adapter for Zero's disposable Mac fixture.
// --fixture prints invented data without permissions or network.
// --pid N reads that process through Accessibility only: no actions, no value
// setters and no consent prompt (AXIsProcessTrusted reports existing consent).
import AppKit
import ApplicationServices
import Foundation

let RAW_SCHEMA = "zero.ax.raw.v1"
let MAX_NODES = 300
let MAX_DEPTH = 12
let MAX_TEXT = 200

func axValue(_ element: AXUIElement, _ name: String) -> CFTypeRef? {
    var value: CFTypeRef?
    let result = AXUIElementCopyAttributeValue(element, name as CFString, &value)
    return result == .success ? value : nil
}

func axString(_ element: AXUIElement, _ name: String) -> String? {
    guard let value = axValue(element, name) else { return nil }
    return value as? String
}

func axBool(_ element: AXUIElement, _ name: String) -> Bool? {
    guard let value = axValue(element, name) else { return nil }
    return (value as? NSNumber)?.boolValue
}

func axElement(_ element: AXUIElement, _ name: String) -> AXUIElement? {
    guard let value = axValue(element, name) else { return nil }
    guard CFGetTypeID(value) == AXUIElementGetTypeID() else { return nil }
    return (value as! AXUIElement)
}

func axElementArray(_ value: CFTypeRef?, limit: Int = 250) -> [AXUIElement] {
    guard let value = value, CFGetTypeID(value) == CFArrayGetTypeID() else { return [] }
    let array = unsafeBitCast(value, to: CFArray.self)
    let count = min(CFArrayGetCount(array), limit)
    var out: [AXUIElement] = []
    for index in 0..<count {
        guard let raw = CFArrayGetValueAtIndex(array, index) else { continue }
        out.append(unsafeBitCast(raw, to: AXUIElement.self))
    }
    return out
}

func axChildren(_ element: AXUIElement) -> [AXUIElement] {
    return axElementArray(axValue(element, kAXChildrenAttribute as String))
}

func axFrame(_ element: AXUIElement) -> [Double]? {
    guard let rawPosition = axValue(element, kAXPositionAttribute as String),
          let rawSize = axValue(element, kAXSizeAttribute as String),
          CFGetTypeID(rawPosition) == AXValueGetTypeID(),
          CFGetTypeID(rawSize) == AXValueGetTypeID() else { return nil }
    var position = CGPoint.zero
    var size = CGSize.zero
    guard AXValueGetValue(rawPosition as! AXValue, .cgPoint, &position),
          AXValueGetValue(rawSize as! AXValue, .cgSize, &size),
          size.width > 0, size.height > 0 else { return nil }
    return [Double(position.x), Double(position.y), Double(size.width), Double(size.height)]
}

func clean(_ value: String?) -> String? {
    guard let value = value else { return nil }
    let collapsed = value.split(whereSeparator: { $0.isWhitespace }).joined(separator: " ")
    return collapsed.isEmpty ? nil : String(collapsed.prefix(MAX_TEXT))
}

func emit(_ object: [String: Any], code: Int32 = 0) -> Never {
    let data = try! JSONSerialization.data(withJSONObject: object, options: [.sortedKeys])
    FileHandle.standardOutput.write(data)
    FileHandle.standardOutput.write(Data([0x0A]))
    exit(code)
}

func fail(_ message: String) -> Never {
    FileHandle.standardError.write(Data((message + "\n").utf8))
    exit(2)
}

func displayInfo(for frame: [Double]?) -> [String: Any] {
    let screens = NSScreen.screens
    let fallback = NSScreen.main ?? screens.first
    var chosen = fallback
    if let frame = frame, let primary = screens.first {
        let axX = frame[0] + frame[2] / 2
        let axY = frame[1] + frame[3] / 2
        let point = CGPoint(x: axX, y: primary.frame.height - axY)
        if let hit = screens.first(where: { $0.frame.contains(point) }) { chosen = hit }
    }
    guard let screen = chosen else {
        return ["points": [0, 0], "pixels": [0, 0], "scale": 1.0, "index": 0]
    }
    let width = Int(screen.frame.width.rounded())
    let height = Int(screen.frame.height.rounded())
    let scale = Double(screen.backingScaleFactor)
    return [
        "points": [width, height],
        "pixels": [Int((Double(width) * scale).rounded()), Int((Double(height) * scale).rounded())],
        "scale": scale,
        "index": screens.firstIndex(of: screen) ?? 0,
        "origin": [Int(screen.frame.minX.rounded()),
                   Int(((screens.first?.frame.maxY ?? screen.frame.maxY) - screen.frame.maxY).rounded())],
    ]
}

final class Walker {
    let focused: AXUIElement?
    let prefix: String
    var rows: [[String: Any]] = []
    var focusedRef: String?
    var visited = 0

    init(prefix: String, focused: AXUIElement?) {
        self.prefix = prefix
        self.focused = focused
    }

    func walk(_ element: AXUIElement, depth: Int, path: String) {
        if depth > MAX_DEPTH || visited >= MAX_NODES || rows.count >= 180 { return }
        visited += 1
        let role = axString(element, kAXRoleAttribute as String) ?? "AXUnknown"
        let subrole = axString(element, kAXSubroleAttribute as String)
        let hidden = axBool(element, "AXHidden") ?? false
        if hidden { return }
        if let frame = axFrame(element), role != "AXWindow" {
            let ref = prefix + "." + path
            let secure = role == "AXSecureTextField" || subrole == "AXSecureTextField"
            var row: [String: Any] = [
                "ref": ref, "role": role, "title": clean(axString(element, kAXTitleAttribute as String))
                    ?? clean(axString(element, kAXDescriptionAttribute as String)) ?? "",
                "frame": frame, "enabled": axBool(element, kAXEnabledAttribute as String) ?? true,
                "hidden": false, "secure": secure,
            ]
            if let subrole = subrole { row["subrole"] = subrole }
            // Never read the value attribute of a secure field.
            if !secure, let value = clean(axString(element, kAXValueAttribute as String)) {
                row["value"] = value
            }
            rows.append(row)
            if let focused = focused, CFEqual(element, focused) { focusedRef = ref }
        }
        for (index, child) in axChildren(element).enumerated() {
            if visited >= MAX_NODES || rows.count >= 180 { break }
            walk(child, depth: depth + 1, path: path + ".\(index)")
        }
    }
}

func liveScene(pid: pid_t) -> [String: Any] {
    guard AXIsProcessTrusted() else {
        return ["schema": RAW_SCHEMA, "status": "not-authorized",
                "message": "Accessibility permission is not granted to this process; no consent prompt was shown."]
    }
    let app = AXUIElementCreateApplication(pid)
    let focusedWindow = axElement(app, kAXFocusedWindowAttribute as String)
    let focusedElement = axElement(app, kAXFocusedUIElementAttribute as String)
    let rawWindows = axElementArray(axValue(app, kAXWindowsAttribute as String), limit: 12)
    var windows: [[String: Any]] = []
    var focusedWindowRef = ""
    var focusedElementRef = ""
    var firstFrame: [Double]?
    for (index, window) in rawWindows.prefix(12).enumerated() {
        let wref = "w\(index + 1)"
        let main = axBool(window, kAXMainAttribute as String) ?? (index == 0)
        let focused = focusedWindow.map { CFEqual(window, $0) } ?? false
        if focused { focusedWindowRef = wref }
        let subrole = axString(window, kAXSubroleAttribute as String)
        let title = clean(axString(window, kAXTitleAttribute as String)) ?? "Window"
        let frame = axFrame(window) ?? [0, 0, 0, 0]
        if firstFrame == nil { firstFrame = frame }
        let overlay = !main && (subrole == "AXDialog" || subrole == "AXSheet" || subrole == "AXSystemDialog")
        let walker = Walker(prefix: wref, focused: focusedElement)
        walker.walk(window, depth: 0, path: "root")
        if focusedElementRef.isEmpty, let ref = walker.focusedRef { focusedElementRef = ref }
        windows.append([
            "ref": wref, "role": subrole == "AXSheet" ? "AXSheet" : "AXWindow",
            "title": title, "frame": frame, "main": main, "focused": focused,
            "layer": overlay ? "overlay" : "normal", "elements": walker.rows,
        ])
    }
    let front = NSWorkspace.shared.frontmostApplication?.processIdentifier == pid
    let display = displayInfo(for: firstFrame)
    if display["points"] as? [Int] == [0, 0] {
        return ["schema": RAW_SCHEMA, "status": "no-display",
                "message": "No display is available to describe scene coordinates."]
    }
    return [
        "schema": RAW_SCHEMA, "status": "ok", "table": "mac-ax", "frame_seq": 0,
        "display": display, "app": ["frontmost": front],
        "focus": ["window": focusedWindowRef, "element": focusedElementRef],
        "windows": windows,
    ]
}

func row(_ ref: String, _ role: String, _ title: String, _ frame: [Double],
         enabled: Bool = true, secure: Bool = false, hidden: Bool = false,
         subrole: String? = nil, value: String? = nil) -> [String: Any] {
    var out: [String: Any] = [
        "ref": ref, "role": role, "title": title, "frame": frame,
        "enabled": enabled, "secure": secure, "hidden": hidden,
    ]
    if let subrole = subrole { out["subrole"] = subrole }
    if let value = value { out["value"] = value }
    return out
}

func fixtureScene() -> [String: Any] {
    let window: [String: Any] = [
        "ref": "w1", "role": "AXWindow", "title": "Zero Fixture (invented)",
        "frame": [100.0, 100.0, 720.0, 420.0], "main": true, "focused": true, "layer": "normal",
        "elements": [
            row("left.open", "AXButton", "Open", [130, 180, 96, 32]),
            row("right.open", "AXButton", "Open", [430, 180, 96, 32]),
            row("w1.passcode", "AXTextField", "Passcode", [130, 230, 240, 24],
                secure: true, subrole: "AXSecureTextField", value: "invented-secret-0000"),
            row("search", "AXTextField", "Search invented notes", [130, 270, 240, 24],
                value: "moth notes"),
            row("hidden.archive", "AXButton", "Archive", [430, 230, 96, 32], hidden: true),
            row("unknown.widget", "AXUnknown", "Mystery widget", [430, 270, 96, 32]),
            row("disabled.save", "AXButton", "Save", [130, 320, 96, 32], enabled: false),
        ],
    ]
    return [
        "schema": RAW_SCHEMA, "status": "ok", "table": "mac-fixture", "frame_seq": 1,
        "display": ["points": [1440, 900], "pixels": [2880, 1800], "scale": 2.0, "index": 0],
        "app": ["frontmost": true],
        "focus": ["window": "w1", "element": "w1.passcode"],
        "windows": [window],
    ]
}

let args = Array(CommandLine.arguments.dropFirst())
if args == ["--fixture"] {
    emit(fixtureScene())
}
if args.count == 2 && args[0] == "--pid", let pid = Int32(args[1]), pid > 0 {
    let scene = liveScene(pid: pid)
    emit(scene, code: scene["status"] as? String == "not-authorized" ? 4 : 0)
}
if args.count == 2 && args[0] == "--app-name" {
    let name = args[1]
    if let app = NSWorkspace.shared.runningApplications.first(where: { $0.localizedName == name }),
       app.activationPolicy == .regular {
        let scene = liveScene(pid: app.processIdentifier)
        emit(scene, code: scene["status"] as? String == "not-authorized" ? 4 : 0)
    }
    emit(["schema": RAW_SCHEMA, "status": "not-found", "message": "No running regular app has that name."], code: 3)
}
fail("Choose --fixture, --pid PID or --app-name NAME")
