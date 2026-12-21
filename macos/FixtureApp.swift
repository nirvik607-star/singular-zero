// Disposable AppKit fixture for owner-run Accessibility observation.
// All text is invented. It performs no file, network or pasteboard work.
// Options: --overlay (start with the notice panel) and --seconds N (quit).
import AppKit
import Foundation

final class AppDelegate: NSObject, NSApplicationDelegate {
    var window: NSWindow!
    var panel: NSPanel!
    var behind: [NSControl] = []

    func applicationDidFinishLaunching(_ notification: Notification) {
        let view = NSView(frame: NSRect(x: 0, y: 0, width: 720, height: 420))
        let left = button("Open", x: 30, y: 180, action: #selector(openPressed(_:)))
        let right = button("Open", x: 330, y: 180, action: #selector(openPressed(_:)))
        let passcode = NSSecureTextField(frame: NSRect(x: 30, y: 120, width: 240, height: 24))
        passcode.placeholderString = "Passcode"
        passcode.stringValue = "invented-secret-0000"
        passcode.setAccessibilityLabel("Passcode")
        let search = NSTextField(frame: NSRect(x: 30, y: 80, width: 240, height: 24))
        search.placeholderString = "Search invented notes"
        search.stringValue = "moth notes"
        search.setAccessibilityLabel("Search invented notes")
        let archive = button("Archive", x: 330, y: 140, action: #selector(openPressed(_:)))
        archive.isHidden = true
        let save = button("Save", x: 30, y: 30, action: #selector(openPressed(_:)))
        save.isEnabled = false
        let mystery = NSBox(frame: NSRect(x: 330, y: 80, width: 140, height: 36))
        mystery.title = "Mystery widget"
        mystery.setAccessibilityLabel("Mystery widget")
        for item in [left, right, archive, save, passcode, search, mystery] {
            view.addSubview(item)
        }
        behind = [left, right, passcode, search, save]

        window = NSWindow(contentRect: NSRect(x: 120, y: 180, width: 720, height: 420),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = "Zero Fixture (invented)"
        window.isMovableByWindowBackground = true
        window.contentView = view
        window.makeKeyAndOrderFront(nil)

        let panelView = NSView(frame: NSRect(x: 0, y: 0, width: 320, height: 160))
        let notice = NSTextField(labelWithString: "Invented update notice")
        notice.frame = NSRect(x: 24, y: 104, width: 260, height: 24)
        let dismiss = button("Dismiss", x: 200, y: 24, action: #selector(dismissNotice(_:)))
        panelView.addSubview(notice)
        panelView.addSubview(dismiss)
        panel = NSPanel(contentRect: NSRect(x: 300, y: 260, width: 320, height: 160),
                        styleMask: [.titled, .closable, .nonactivatingPanel],
                        backing: .buffered, defer: false)
        panel.title = "Transient notice"
        panel.level = .floating
        panel.isReleasedWhenClosed = false
        panel.contentView = panelView

        NSApp.activate(ignoringOtherApps: true)
        if CommandLine.arguments.contains("--overlay") {
            showNotice()
        }
        if let index = CommandLine.arguments.firstIndex(of: "--notice-after"),
           index + 1 < CommandLine.arguments.count,
           let delay = Double(CommandLine.arguments[index + 1]), delay > 0 {
            Timer.scheduledTimer(withTimeInterval: delay, repeats: false) { _ in
                self.showNotice()
            }
        }
        if let index = CommandLine.arguments.firstIndex(of: "--seconds"),
           index + 1 < CommandLine.arguments.count,
           let seconds = Double(CommandLine.arguments[index + 1]), seconds > 0 {
            Timer.scheduledTimer(withTimeInterval: seconds, repeats: false) { _ in
                NSApp.terminate(nil)
            }
        }
    }

    func button(_ title: String, x: CGFloat, y: CGFloat, action: Selector) -> NSButton {
        let item = NSButton(title: title, target: self, action: action)
        item.frame = NSRect(x: x, y: y, width: 96, height: 32)
        item.setAccessibilityLabel(title)
        return item
    }

    @objc func openPressed(_ sender: Any?) {
        window.title = "Zero Fixture (invented) — opened"
    }

    @objc func showNotice() {
        behind.forEach { $0.isEnabled = false }
        panel.makeKeyAndOrderFront(nil)
    }

    @objc func dismissNotice(_ sender: Any?) {
        panel.orderOut(nil)
        behind.forEach { $0.isEnabled = true }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        true
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
