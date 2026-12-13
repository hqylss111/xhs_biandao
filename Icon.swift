// Build with "swift Icon.swift /absolute/path/AppIcon.iconset".
import AppKit
import Foundation

private let rgb = CGColorSpace(name: CGColorSpace.sRGB)!

private func color(_ hex: Int, _ alpha: CGFloat = 1) -> CGColor {
    CGColor(colorSpace: rgb, components: [
        CGFloat((hex >> 16) & 255) / 255,
        CGFloat((hex >> 8) & 255) / 255,
        CGFloat(hex & 255) / 255,
        alpha
    ])!
}

private func rounded(_ rect: CGRect, _ radius: CGFloat) -> CGPath {
    CGPath(roundedRect: rect, cornerWidth: radius, cornerHeight: radius, transform: nil)
}

// An 824-point silhouette on a 1024-point canvas leaves room for the dock shadow.
private func tile() -> CGPath {
    let p = CGMutablePath()
    p.move(to: CGPoint(x: 512, y: 100))
    for i in 0..<4 {
        let t = CGAffineTransform(translationX: 512, y: 512).rotated(by: CGFloat(i) * .pi / 2)
        p.addLine(to: CGPoint(x: 163, y: -412), transform: t)
        p.addCurve(to: CGPoint(x: 357, y: -357),
                   control1: CGPoint(x: 273, y: -412),
                   control2: CGPoint(x: 317, y: -397), transform: t)
        p.addCurve(to: CGPoint(x: 412, y: -163),
                   control1: CGPoint(x: 397, y: -317),
                   control2: CGPoint(x: 412, y: -273), transform: t)
    }
    p.closeSubpath()
    return p
}

private func render(size: Int) throws -> Data {
    guard let g = CGContext(data: nil, width: size, height: size, bitsPerComponent: 8,
                            bytesPerRow: 0, space: rgb,
                            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else {
        throw CocoaError(.fileWriteUnknown)
    }
    let scale = CGFloat(size) / 1024
    g.translateBy(x: 0, y: CGFloat(size))
    g.scaleBy(x: scale, y: -scale)
    func paint(_ path: CGPath, _ fill: CGColor) {
        g.setFillColor(fill)
        g.addPath(path)
        g.fillPath()
    }
    func shade(_ path: CGPath, _ colors: [CGColor], from: CGPoint, to: CGPoint) {
        g.saveGState()
        g.addPath(path)
        g.clip()
        let gradient = CGGradient(colorsSpace: rgb, colors: colors as CFArray, locations: nil)!
        g.drawLinearGradient(gradient, start: from, end: to,
                             options: [.drawsBeforeStartLocation, .drawsAfterEndLocation])
        g.restoreGState()
    }
    func shadow(_ path: CGPath, y: CGFloat, blur: CGFloat, alpha: CGFloat, fill: Int) {
        g.saveGState()
        g.setShadow(offset: CGSize(width: 0, height: -y * scale), blur: blur * scale,
                    color: color(0x041B13, alpha))
        paint(path, color(fill))
        g.restoreGState()
    }
    let base = tile()
    shadow(base, y: 16, blur: 28, alpha: 0.29, fill: 0x105341)
    shade(base, [color(0x439778), color(0x206451), color(0x0B433A)],
          from: CGPoint(x: 306, y: 89), to: CGPoint(x: 692, y: 891))
    g.saveGState()
    g.addPath(base)
    g.clip()
    g.addPath(base)
    g.setStrokeColor(color(0xEDFFF4, 0.17))
    g.setLineWidth(9)
    g.strokePath()
    g.restoreGState()

    let board = rounded(CGRect(x: 232, y: 398, width: 560, height: 374), 56)
    shadow(board, y: 18, blur: 27, alpha: 0.37, fill: 0xE3E4D7)
    shade(board, [color(0xFCFAE9),color(0xFFFFF9),color(0xE7E9DB)],
          from: CGPoint(x: 512, y: 480), to: CGPoint(x: 512, y: 779))
    let rail = rounded(CGRect(x: 232, y: 398, width: 560, height: 98), 18)
    paint(rail, color(0xFFF9E9))
    func stripes(direction: CGFloat) {
        g.saveGState()
        g.addPath(rail)
        g.clip()
        let marks = CGMutablePath()
        for i in 0..<4 {
            let x = 266 + CGFloat(i) * 140
            let offset = 36 * direction
            marks.move(to: CGPoint(x: x - offset, y: 389))
            marks.addLine(to: CGPoint(x: x + 72 - offset, y: 389))
            marks.addLine(to: CGPoint(x: x + 72 + offset, y: 505))
            marks.addLine(to: CGPoint(x: x + offset, y: 505))
            marks.closeSubpath()
        }
        shade(marks, [color(0x205848),color(0x103F37)],
              from: CGPoint(x: 512, y: 398), to: CGPoint(x: 512, y: 496))
        g.restoreGState()
    }
    stripes(direction: -1)
    g.saveGState()
    g.translateBy(x: 232, y: 398)
    g.rotate(by: -.pi / 16)
    g.translateBy(x: -232, y: -502)
    shadow(rail, y: 7, blur: 12, alpha: 0.26, fill: 0xFFF9E9)
    shade(rail, [color(0xFFFFF7), color(0xF9EFD9)],
          from: CGPoint(x: 400, y: 408), to: CGPoint(x: 400, y: 489))
    stripes(direction: 1)
    g.restoreGState()

    let play = CGMutablePath()
    play.move(to: CGPoint(x: 454, y: 567))
    play.addQuadCurve(to: CGPoint(x: 483, y: 551), control: CGPoint(x: 454, y: 534))
    play.addLine(to: CGPoint(x: 598, y: 617))
    play.addQuadCurve(to: CGPoint(x: 598, y: 651), control: CGPoint(x: 628, y: 634))
    play.addLine(to: CGPoint(x: 483, y: 717))
    play.addQuadCurve(to: CGPoint(x: 454, y: 701), control: CGPoint(x: 454, y: 734))
    play.closeSubpath()
    shade(play, [color(0x338363), color(0x155848)],
          from: CGPoint(x: 498, y: 548), to: CGPoint(x: 537, y: 718))
    guard let output = g.makeImage(),
          let png = NSBitmapImageRep(cgImage: output).representation(using: .png, properties: [:]) else {
        throw CocoaError(.fileWriteUnknown)
    }
    return png
}

guard CommandLine.arguments.count == 2, CommandLine.arguments[1].hasPrefix("/") else {
    FileHandle.standardError.write(Data("需要提供 .iconset 输出目录的绝对路径\n".utf8))
    exit(2)
}
let directory = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
for points in [16, 32, 128, 256, 512] {
    for factor in [1, 2] {
        let suffix = factor == 1 ? "" : "@2x"
        let path = directory.appendingPathComponent("icon_\(points)x\(points)\(suffix).png")
        try render(size: points * factor).write(to: path, options: .atomic)
    }
}
