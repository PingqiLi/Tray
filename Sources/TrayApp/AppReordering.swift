import AppKit
import SwiftUI

/// The original row stays in the list, with a fixed horizontal origin and width.
struct AppListReorderState: Equatable {
    static let rowHeight: CGFloat = 64
    static let rowStride: CGFloat = 65
    let originalIDs: [String]
    let draggedID: String
    private(set) var ids: [String]
    private(set) var rowTop: CGFloat
    private(set) var pointerY: CGFloat
    private let grabOffset: CGFloat

    init?(ids: [String], draggedID: String, pointerY: CGFloat, contentTop: CGFloat) {
        guard let index = ids.firstIndex(of: draggedID) else { return nil }
        originalIDs = ids; self.ids = ids; self.draggedID = draggedID
        rowTop = CGFloat(index) * Self.rowStride
        self.pointerY = pointerY
        grabOffset = pointerY - contentTop - rowTop
    }

    mutating func update(pointerY: CGFloat, contentTop: CGFloat, viewportHeight: CGFloat) {
        self.pointerY = pointerY
        // Clamp the entire row to the list's visible viewport.
        let minimum = max(0, contentTop)
        let contentBottom = contentTop + CGFloat(ids.count) * Self.rowStride
        let maximum = max(minimum, min(viewportHeight, contentBottom) - Self.rowHeight)
        let visibleTop = min(maximum, max(minimum, pointerY - grabOffset))
        rowTop = visibleTop - contentTop
        let target = min(ids.count - 1, max(0, Int((rowTop + Self.rowHeight / 2) / Self.rowStride)))
        guard let source = ids.firstIndex(of: draggedID), source != target else { return }
        ids.remove(at: source)
        ids.insert(draggedID, at: target)
    }

    var destination: Int? {
        guard let source = originalIDs.firstIndex(of: draggedID),
              let target = ids.firstIndex(of: draggedID), source != target else { return nil }
        return target > source ? target + 1 : target
    }

    func scrollStep(viewportHeight: CGFloat) -> CGFloat {
        let edge = min(32, viewportHeight / 3)
        guard edge > 0 else { return 0 }
        if pointerY < edge { return -8 * min(1, (edge - pointerY) / edge) }
        if pointerY > viewportHeight - edge { return 8 * min(1, (pointerY - viewportHeight + edge) / edge) }
        return 0
    }
}

struct AppReorderHandle: View {
    let name: String
    var active = false
    @State private var hovering = false

    var body: some View {
        VStack(spacing: 3) {
            ForEach(0..<3) { _ in
                HStack(spacing: 3) {
                    Circle().frame(width: 2.5, height: 2.5)
                    Circle().frame(width: 2.5, height: 2.5)
                }
            }
        }
        .foregroundStyle(active ? Color.accentColor : hovering ? Color.primary : Color.secondary)
        .frame(width: 20, height: 40)
        .background(Color.primary.opacity(hovering || active ? 0.06 : 0), in: RoundedRectangle(cornerRadius: 5))
        .contentShape(Rectangle())
        .onHover { hovering = $0 }
        .help("按住上下拖动，调整 \(name) 的顺序")
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("调整 \(name) 的顺序")
        .accessibilityHint("按住上下拖动，或使用上移、下移操作。")
    }
}

struct AppListTopPreference: PreferenceKey {
    static let defaultValue: CGFloat = 0
    static func reduce(value: inout CGFloat, nextValue: () -> CGFloat) { value = nextValue() }
}

/// Scroll the existing list at its edges while the handle retains the gesture.
@MainActor final class AppListScrollController: ObservableObject {
    weak var probe: NSView?

    func scroll(by amount: CGFloat) -> CGFloat {
        guard amount != 0, let scroll = probe?.enclosingScrollView,
              let document = scroll.documentView else { return 0 }
        let clip = scroll.contentView
        let original = clip.bounds.origin
        let direction: CGFloat = document.isFlipped ? 1 : -1
        let maximum = max(document.bounds.minY, document.bounds.maxY - clip.bounds.height)
        let next = min(maximum, max(document.bounds.minY, original.y + amount * direction))
        guard next != original.y else { return 0 }
        clip.scroll(to: NSPoint(x: original.x, y: next))
        scroll.reflectScrolledClipView(clip)
        return (next - original.y) * direction
    }
}

struct AppListScrollReader: NSViewRepresentable {
    let controller: AppListScrollController
    func makeNSView(context: Context) -> NSView {
        let view = NSView()
        controller.probe = view
        return view
    }
    func updateNSView(_ nsView: NSView, context: Context) {}
}
