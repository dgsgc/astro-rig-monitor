// Draws the app icon: the suite's green crosshair on a dark tile, as on the iPhone app, the Windows app
// and the web page (design: dgsgc.github.io design/README.md).
//
//     swift mac/tools/make_icon.swift      → mac/Resources/AppIcon.icns
//
// (mac/build.sh runs it when the icon is missing.)

import AppKit
import CoreGraphics
import Foundation
import ImageIO
import UniformTypeIdentifiers

/// In sRGB: plain CGColor(red:…) is another colour space, which made the tile lighter than the other icons.
func color(_ hex: UInt32, _ a: CGFloat = 1) -> CGColor {
    CGColor(srgbRed: CGFloat((hex >> 16) & 0xff) / 255, green: CGFloat((hex >> 8) & 0xff) / 255,
            blue: CGFloat(hex & 0xff) / 255, alpha: a)
}

/// Draws on a 1024-point canvas (y up), scaled to `size` pixels.
func draw(size: Int) -> CGImage {
    let ctx = CGContext(data: nil, width: size, height: size, bitsPerComponent: 8, bytesPerRow: 0,
                        space: CGColorSpace(name: CGColorSpace.sRGB)!,
                        bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    ctx.scaleBy(x: CGFloat(size) / 1024, y: CGFloat(size) / 1024)

    // Tile (macOS icon grid: 824 pt square, 185 pt corner radius, centred).
    let tile = CGRect(x: 100, y: 100, width: 824, height: 824)
    let path = CGPath(roundedRect: tile, cornerWidth: 185, cornerHeight: 185, transform: nil)
    ctx.saveGState()
    ctx.setShadow(offset: CGSize(width: 0, height: -10), blur: 24, color: color(0x000000, 0.35))
    ctx.addPath(path); ctx.setFillColor(color(0x0b1020)); ctx.fillPath()
    ctx.restoreGState()
    ctx.addPath(path); ctx.setFillColor(color(0x171b21)); ctx.fillPath()

    // Crosshair, in the iPhone icon's proportions (line 70/1024 of its full tile), scaled to the 824 tile.
    let c = CGPoint(x: 512, y: 512), k: CGFloat = 824.0 / 1024.0
    let line = 70 * k, ring = 256 * k, tickIn = 140 * k, tickOut = 328 * k
    ctx.setStrokeColor(color(0x4fb06d)); ctx.setLineWidth(line)
    ctx.strokeEllipse(in: CGRect(x: c.x - ring, y: c.y - ring, width: 2 * ring, height: 2 * ring))
    ctx.setLineCap(.butt)
    for (dx, dy) in [(0.0, 1.0), (0.0, -1.0), (1.0, 0.0), (-1.0, 0.0)] {
        ctx.move(to: CGPoint(x: c.x + tickIn * dx, y: c.y + tickIn * dy))
        ctx.addLine(to: CGPoint(x: c.x + tickOut * dx, y: c.y + tickOut * dy))
    }
    ctx.strokePath()
    return ctx.makeImage()!
}

let here = URL(fileURLWithPath: CommandLine.arguments[0]).deletingLastPathComponent().deletingLastPathComponent()
let set = URL(fileURLWithPath: NSTemporaryDirectory()).appendingPathComponent("AppIcon.iconset")
try? FileManager.default.removeItem(at: set)
try FileManager.default.createDirectory(at: set, withIntermediateDirectories: true)
for (pts, scale) in [(16, 1), (16, 2), (32, 1), (32, 2), (128, 1), (128, 2), (256, 1), (256, 2), (512, 1), (512, 2)] {
    let name = "icon_\(pts)x\(pts)\(scale == 2 ? "@2x" : "").png"
    let dest = CGImageDestinationCreateWithURL(set.appendingPathComponent(name) as CFURL,
                                               UTType.png.identifier as CFString, 1, nil)!
    CGImageDestinationAddImage(dest, draw(size: pts * scale), nil)
    CGImageDestinationFinalize(dest)
}
let out = here.appendingPathComponent("Resources/AppIcon.icns")
let p = Process()
p.executableURL = URL(fileURLWithPath: "/usr/bin/iconutil")
p.arguments = ["-c", "icns", set.path, "-o", out.path]
try p.run(); p.waitUntilExit()
print(p.terminationStatus == 0 ? "wrote \(out.path)" : "iconutil failed")
