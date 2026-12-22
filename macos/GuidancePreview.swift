// Explicit read-only teaching preview: draws one outline and bubble from a
// zero_core.guidance JSON file over the current display. Borderless,
// non-activating and click-through. No input, capture or network.
// Usage: swift macos/GuidancePreview.swift --file guidance.json --seconds 3
import AppKit
import Foundation

struct Shape {
    let target: CGRect
    let outline: CGRect
    let anchor: CGPoint
    let bubble: CGRect
    let text: String
    let displayIndex: Int
    let displayHeight: CGFloat
}

func fail(_ message: String) -> Never {
    FileHandle.standardError.write(Data((message + "\n").utf8))
    exit(2)
}

func rect(_ value: Any?, _ name: String) -> [CGFloat] {
    guard let array = value as? [NSNumber], array.count == 4 else { fail("bad \(name)") }
    return array.map { CGFloat($0.doubleValue) }
}

func loadShape(_ path: String) -> Shape {
    guard let data = try? Data(contentsOf: URL(fileURLWithPath: path)),
          let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
          let target = object["target"], let outline = object["outline"],
          let anchor = object["anchor"] as? [NSNumber], anchor.count == 2,
          let bubble = object["bubble"] as? [String: Any],
          let text = bubble["text"] as? String,
          let display = object["display_points"] as? [NSNumber], display.count == 2 else {
        fail("expected zero_core.guidance JSON with target/outline/anchor/bubble/display_points")
    }
    let t = rect(target, "target"), o = rect(outline, "outline")
    let bw = rect([bubble["x"] as Any, bubble["y"] as Any, bubble["w"] as Any, bubble["h"] as Any], "bubble")
    let height = CGFloat(display[1].doubleValue)
    guard height > 0 else { fail("bad display height") }
    // JSON rectangles use top-left screen points. AppKit view coordinates are
    // bottom-left, so flip each y within the primary display height.
    func flipped(_ r: [CGFloat]) -> CGRect {
        CGRect(x: r[0], y: height - r[1] - r[3], width: r[2], height: r[3])
    }
    let a = CGPoint(x: CGFloat(anchor[0].doubleValue), y: height - CGFloat(anchor[1].doubleValue))
    return Shape(target: flipped(t), outline: flipped(o), anchor: a, bubble: flipped(bw),
                 text: String(text.prefix(80)), displayIndex: object["display_index"] as? Int ?? 0, displayHeight: height)
}

final class PreviewView: NSView {
    let shape: Shape

    init(frame: NSRect, shape: Shape) {
        self.shape = shape
        super.init(frame: frame)
    }

    required init?(coder: NSCoder) { fatalError("unused") }
    override var isOpaque: Bool { false }

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        ctx.clear(bounds)
        let local = { (r: CGRect) -> CGRect in
            CGRect(x: r.minX - self.frame.minX, y: r.minY - self.frame.minY,
                   width: r.width, height: r.height)
        }
        // Soft outline around the real target, plus a small anchor dot.
        let outline = local(shape.outline)
        let path = NSBezierPath(roundedRect: outline, xRadius: 7, yRadius: 7)
        path.lineWidth = 3
        NSColor.systemBlue.withAlphaComponent(0.95).setStroke()
        path.stroke()
        let anchor = local(CGRect(x: shape.anchor.x - 3, y: shape.anchor.y - 3, width: 6, height: 6))
        NSColor.white.withAlphaComponent(0.95).setFill()
        NSBezierPath(ovalIn: anchor).fill()
        NSColor.systemBlue.setFill()
        NSBezierPath(ovalIn: anchor.insetBy(dx: 1.5, dy: 1.5)).fill()

        // Short teaching bubble, drawn above the outline by geometry.
        let bubble = local(shape.bubble)
        let bubblePath = NSBezierPath(roundedRect: bubble, xRadius: 10, yRadius: 10)
        NSColor.black.withAlphaComponent(0.86).setFill()
        bubblePath.fill()
        NSColor.white.withAlphaComponent(0.35).setStroke()
        bubblePath.lineWidth = 1
        bubblePath.stroke()
        let style = NSMutableParagraphStyle()
        style.alignment = .center
        style.lineBreakMode = .byTruncatingTail
        let attrs: [NSAttributedString.Key: Any] = [
            .font: NSFont.systemFont(ofSize: 13, weight: .semibold),
            .foregroundColor: NSColor.white,
            .paragraphStyle: style,
        ]
        let textRect = bubble.insetBy(dx: 10, dy: 8)
        let size = (shape.text as NSString).size(withAttributes: attrs)
        let drawY = textRect.minY + max(0, (textRect.height - size.height) / 2)
        (shape.text as NSString).draw(in: CGRect(x: textRect.minX, y: drawY,
                                                 width: textRect.width, height: size.height),
                                      withAttributes: attrs)
    }
}

let args = Array(CommandLine.arguments.dropFirst())
guard let fileIndex = args.firstIndex(of: "--file"), fileIndex + 1 < args.count else {
    fail("usage: GuidancePreview --file guidance.json [--seconds N]")
}
let shape = loadShape(args[fileIndex + 1])
var seconds = 3.0
if let index = args.firstIndex(of: "--seconds"), index + 1 < args.count,
   let value = Double(args[index + 1]), value > 0 { seconds = value }

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let screens = NSScreen.screens
guard screens.indices.contains(shape.displayIndex) else { fail("display unavailable") }
let screen = screens[shape.displayIndex]
guard abs(screen.frame.height - shape.displayHeight) < 1 else { fail("display changed") }
let window = NSWindow(contentRect: screen.frame, styleMask: [.borderless], backing: .buffered, defer: false)
window.isOpaque = false
window.backgroundColor = .clear
window.hasShadow = false
window.ignoresMouseEvents = true
window.level = .floating
window.collectionBehavior = [.canJoinAllSpaces, .transient, .ignoresCycle]
window.isReleasedWhenClosed = false
window.contentView = PreviewView(frame: CGRect(origin: .zero, size: screen.frame.size), shape: shape)
window.orderFrontRegardless()
Timer.scheduledTimer(withTimeInterval: seconds, repeats: false) { _ in
    window.orderOut(nil)
    NSApp.terminate(nil)
}
app.run()
