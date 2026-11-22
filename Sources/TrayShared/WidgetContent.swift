import AppKit
import SwiftUI

struct TrayAppIcon: View {
    let manifest: AppManifest
    let size: CGFloat
    var body: some View {
        Group {
            if let data = manifest.iconPNG, let image = NSImage(data: data) {
                Image(nsImage: image).resizable().interpolation(.high).scaledToFit()
            } else {
                Image(systemName: fallback).resizable().scaledToFit()
                    .padding(size * 0.16).foregroundStyle(.secondary)
            }
        }.frame(width: size, height: size).accessibilityHidden(true)
    }
    private var fallback: String {
        guard let symbol = manifest.symbol,
              NSImage(systemSymbolName: symbol, accessibilityDescription: nil) != nil else { return "app" }
        return symbol
    }
}

struct TrayWidgetContent: View {
    let apps: [Registration]
    let capacity: Int
    var error: String?
    private var displayed: [Registration] { Array(apps.prefix(capacity)) }
    private var columns: Int { capacity == 1 ? 1 : capacity == 4 ? 4 : 2 }

    var body: some View {
        if let error {
            VStack(spacing: 10) {
                Text(error).font(.caption).foregroundStyle(.secondary)
                Link("打开 Tray", destination: URL(string: "tray://manage")!).buttonStyle(.plain)
            }.multilineTextAlignment(.center).frame(maxWidth: .infinity, maxHeight: .infinity)
        } else if displayed.isEmpty {
            Link("添加应用", destination: URL(string: "tray://manage")!)
                .font(.callout).foregroundStyle(.secondary).buttonStyle(.plain)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
        } else {
            VStack(spacing: 8) {
                Spacer(minLength: 0)
                LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 8), count: columns), spacing: 22) {
                    ForEach(displayed) { app in
                        Link(destination: app.manifest.widgetURL) {
                            VStack(spacing: 8) {
                                TrayAppIcon(manifest: app.manifest, size: capacity == 1 ? 54 : 38)
                                Text(app.manifest.name)
                                    .font(.system(size: capacity == 1 ? 13 : 11))
                                    .lineLimit(2).multilineTextAlignment(.center)
                                    .frame(height: capacity == 1 ? 34 : 28, alignment: .top)
                            }.frame(maxWidth: .infinity).contentShape(Rectangle())
                        }.buttonStyle(.plain).accessibilityLabel("打开 \(app.manifest.name)")
                    }
                }
                Spacer(minLength: 0)
                if apps.count > capacity {
                    Link("更多", destination: URL(string: "tray://manage")!)
                        .font(.caption2).foregroundStyle(.secondary).buttonStyle(.plain)
                }
            }.frame(maxWidth: .infinity, maxHeight: .infinity)
        }
    }
}
