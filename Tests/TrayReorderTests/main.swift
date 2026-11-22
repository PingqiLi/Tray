import AppKit
import Foundation

func expect(_ condition: @autoclosure () -> Bool, _ reason: String) {
    guard condition() else { fatalError(reason) }
}

@main struct ReorderChecks {
    @MainActor static func main() throws {
        let ids = ["local.a", "local.b", "local.c", "local.d", "local.e", "local.f"]
        var drag = AppListReorderState(ids: ids, draggedID: ids[0], pointerY: 20, contentTop: 0)!
        drag.update(pointerY: 20, contentTop: 0, viewportHeight: 325)
        expect(drag.rowTop == 0 && drag.ids == ids, "Picking up the handle must not jump the row")
        drag.update(pointerY: 118, contentTop: 0, viewportHeight: 325)
        expect(drag.rowTop == 98 && drag.ids == [ids[1], ids[2], ids[0], ids[3], ids[4], ids[5]],
               "The row must follow the grab point and make space across multiple rows")
        drag.update(pointerY: 118, contentTop: 0, viewportHeight: 325)
        expect(drag.rowTop == 98 && drag.ids[2] == ids[0], "A stationary pointer must not bounce between slots")
        drag.update(pointerY: 20, contentTop: 0, viewportHeight: 325)
        expect(drag.rowTop == 0 && drag.ids == ids && drag.destination == nil, "Reversing the drag must restore the original order")

        let apps = ids.map { Registration(manifest: AppManifest(id: $0, name: $0,
            launch: LaunchTarget(kind: "url", value: "https://example.invalid/")), visible: $0 != ids[2]) }
        let original = Registry(apps: apps)
        for id in ids {
            let source = ids.firstIndex(of: id)!
            var state = AppListReorderState(ids: ids, draggedID: id,
                pointerY: CGFloat(source) * 65 + 20 - 65, contentTop: -65)!
            for pointer in stride(from: -200, through: 600, by: 7) {
                state.update(pointerY: CGFloat(pointer), contentTop: -65, viewportHeight: 260)
                let top = state.rowTop - 65
                expect(top >= 0 && top + 64 <= 260, "Even an outside pointer must keep the entire row in the viewport")
                expect(Set(state.ids) == Set(ids) && state.ids.count == ids.count, "Dragging must preserve every app exactly once")
                var saved = original
                if let destination = state.destination { saved.move(id, to: destination) }
                expect(saved.apps.map(\.id) == state.ids, "Dropping must save the exact order shown on screen")
                expect(saved.apps.first(where: { $0.id == ids[2] })?.visible == false, "Dragging must preserve visibility")
                expect(original.apps == apps, "Preview and cancellation must never mutate the stored registry")
            }
        }

        var scrolled = AppListReorderState(ids: ids, draggedID: ids[2], pointerY: 85, contentTop: -65)!
        scrolled.update(pointerY: 150, contentTop: -65, viewportHeight: 260)
        let before = scrolled.rowTop - 65
        scrolled.update(pointerY: 150, contentTop: -97, viewportHeight: 260)
        expect(scrolled.rowTop - 97 == before, "Scrolling underneath the pointer must not move the grabbed row on screen")
        expect(scrolled.scrollStep(viewportHeight: 260) == 0, "The middle of the viewport must not scroll")
        scrolled.update(pointerY: -500, contentTop: -97, viewportHeight: 260)
        expect(scrolled.scrollStep(viewportHeight: 260) == -8, "Top-edge scrolling must be bounded")
        scrolled.update(pointerY: 500, contentTop: -97, viewportHeight: 260)
        expect(scrolled.scrollStep(viewportHeight: 260) == 8, "Bottom-edge scrolling must be bounded")
        expect(AppListReorderState(ids: ids, draggedID: "missing", pointerY: 0, contentTop: 0) == nil, "A removed app must not start a drag")

        let scroll = NSScrollView(frame: NSRect(x: 0, y: 0, width: 400, height: 150))
        let document = FlippedDocument(frame: NSRect(x: 0, y: 0, width: 400, height: 650))
        let probe = NSView(frame: .zero)
        document.addSubview(probe); scroll.documentView = document
        let controller = AppListScrollController(); controller.probe = probe
        expect(controller.scroll(by: 8) == 8, "Edge scrolling must move the existing scroll view")
        expect(controller.scroll(by: 10000) <= 500, "Edge scrolling must stop at the document boundary")
        expect(controller.scroll(by: 8) == 0, "The final row must not cause endless scrolling")
        expect(scroll.contentView.bounds.origin.x == 0, "Edge scrolling must never move the list sideways")
        print("拖动回归检查通过：抓取位置、连续换位、往返稳定、上下边界、滚动定位、保存顺序与取消隔离。")
    }
}

final class FlippedDocument: NSView {
    override var isFlipped: Bool { true }
}
