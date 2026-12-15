// OCR a PDF page with Apple Vision.
//   ocr file.pdf               every text box of each page, the whole page and each quarter
//   ocr file.pdf rects.txt     only the given regions; rects.txt lines: "id page x y w h" (0…1, top left)
// Output: "page tile x y w h<TAB>text", coordinates of the whole page, from the top left, 0…1.
import Foundation
import PDFKit
import Vision

let args = CommandLine.arguments
let url = URL(fileURLWithPath: args[1])
guard let doc = PDFDocument(url: url) else { fatalError("cannot open \(args[1])") }
var wanted: [(String, Int, CGRect)] = []
if args.count > 2 {
    for line in try String(contentsOfFile: args[2], encoding: .utf8).split(separator: "\n") {
        let f = line.split(separator: " ").map(String.init)
        wanted.append((f[0], Int(f[1])!, CGRect(x: Double(f[2])!, y: Double(f[3])!, width: Double(f[4])!, height: Double(f[5])!)))
    }
}
func render(_ i: Int) -> CGImage {
    let page = doc.page(at: i)!
    let box = page.bounds(for: .mediaBox)
    let scale = CGFloat(Double(ProcessInfo.processInfo.environment["OCR_SCALE"] ?? "6") ?? 6)
    let w = Int(box.width * scale), h = Int(box.height * scale)
    let ctx = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
                        bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    ctx.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1)); ctx.fill(CGRect(x: 0, y: 0, width: w, height: h))
    ctx.scaleBy(x: scale, y: scale)
    page.draw(with: .mediaBox, to: ctx)
    return ctx.makeImage()!
}
func read(_ img: CGImage, _ t: CGRect, _ page: Int, _ tag: String) throws {
    let W = CGFloat(img.width), H = CGFloat(img.height)
    let r = CGRect(x: max(0, t.minX) * W, y: max(0, t.minY) * H,
                   width: (min(1, t.maxX) - max(0, t.minX)) * W, height: (min(1, t.maxY) - max(0, t.minY)) * H)
    let crop = img.cropping(to: r)!
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = .accurate
    req.usesLanguageCorrection = false
    req.recognitionLanguages = ["en-US"]
    try VNImageRequestHandler(cgImage: crop, options: [:]).perform([req])
    for o in req.results ?? [] {
        guard let s = o.topCandidates(1).first else { continue }
        let b = o.boundingBox
        print(String(format: "%d %@ %.4f %.4f %.4f %.4f\t%@", page, tag, (r.minX + b.minX * r.width) / W, (r.minY + (1 - b.maxY) * r.height) / H,
                     b.width * r.width / W, b.height * r.height / H, s.string))
    }
}
var images: [Int: CGImage] = [:]
if wanted.isEmpty {
    for i in 0..<doc.pageCount {
        let img = render(i)
        try read(img, CGRect(x: 0, y: 0, width: 1, height: 1), i, "0")
        for (k, o) in [(0.0, 0.0), (0.5, 0.0), (0.0, 0.5), (0.5, 0.5)].enumerated() {
            try read(img, CGRect(x: o.0 - 0.02, y: o.1 - 0.02, width: 0.54, height: 0.54), i, String(k + 1))
        }
    }
} else {
    for (tag, page, rect) in wanted {
        if images[page] == nil { images[page] = render(page) }
        try read(images[page]!, rect, page, tag)
    }
}
