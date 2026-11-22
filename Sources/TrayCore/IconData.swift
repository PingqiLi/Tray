import AppKit
import Foundation

public enum TrayIconData {
    public static func validate(_ data: Data) throws {
        guard data.count <= 65_536, data.count >= 24,
              data.prefix(8) == Data([137, 80, 78, 71, 13, 10, 26, 10]),
              data[12..<16] == Data("IHDR".utf8) else {
            throw TrayError.invalid("图标需要 64 KiB 以内的 PNG。")
        }
        let bytes = [UInt8](data)
        func dimension(_ start: Int) -> UInt32 {
            bytes[start..<start+4].reduce(UInt32(0)) { ($0 << 8) | UInt32($1) }
        }
        guard (1...512).contains(dimension(16)), (1...512).contains(dimension(20)),
              NSImage(data: data) != nil else {
            throw TrayError.invalid("图标尺寸最大 512×512，且必须是有效的 PNG 图片。")
        }
    }
    public static func prepare(from url: URL) throws -> Data {
        let attributes = try FileManager.default.attributesOfItem(atPath: url.path)
        guard ((attributes[.size] as? NSNumber)?.intValue ?? Int.max) <= 10_485_760,
              let image = NSImage(contentsOf: url), image.size.width > 0, image.size.height > 0,
              let bitmap = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: 128, pixelsHigh: 128,
                  bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
                  colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0),
              let context = NSGraphicsContext(bitmapImageRep: bitmap) else {
            throw TrayError.invalid("无法读取图标。请使用 PNG、JPEG 或 ICNS，文件不超过 10 MiB。")
        }
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = context
        context.imageInterpolation = .high
        let scale = min(128 / image.size.width, 128 / image.size.height)
        let width = image.size.width * scale, height = image.size.height * scale
        image.draw(in: NSRect(x: (128-width)/2, y: (128-height)/2, width: width, height: height))
        NSGraphicsContext.restoreGraphicsState()
        guard let data = bitmap.representation(using: .png, properties: [:]) else {
            throw TrayError.invalid("图标转换失败。")
        }
        try validate(data); return data
    }
}
