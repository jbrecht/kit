// macOS backend for pdfcheck.py: PDFKit does what poppler's pdfinfo, pdftoppm and pdftotext do,
// plus the link listing poppler has no tool for. pdfcheck.py compiles and caches it; it isn't run by hand.
//
//   pdfkit info <pdf>                                       -> "pages N"
//   pdfkit render <pdf> <outdir> <stem> <dpi> <first> <last> <png|ppm>
//                                                           -> <outdir>/<stem>-p<N>.<ext>
//   pdfkit text <pdf> <first> <last>                        -> each page's text, then a form feed
//   pdfkit links <pdf>                                      -> page \t kind \t target \t link text
import AppKit
import Foundation
import PDFKit

func fail(_ message: String) -> Never {
  FileHandle.standardError.write((message + "\n").data(using: .utf8)!)
  exit(2)
}

func open(_ path: String) -> PDFDocument {
  guard let doc = PDFDocument(url: URL(fileURLWithPath: path)) else { fail("\(path): not a PDF") }
  if doc.isLocked { fail("\(path): encrypted, can't be read") }
  return doc
}

// The page's media box at dpi, on white, in the page's displayed orientation. RGBA, 8 bits a channel.
func rasterize(_ page: PDFPage, dpi: Double) -> (CGImage, Int, Int) {
  let box = page.bounds(for: .mediaBox)
  let quarter = ((page.rotation % 360) + 360) % 360 / 90
  let (pw, ph) = quarter % 2 == 1 ? (box.height, box.width) : (box.width, box.height)
  let scale = dpi / 72
  let w = Int((pw * scale).rounded()), h = Int((ph * scale).rounded())
  guard let ctx = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4,
                            space: CGColorSpaceCreateDeviceRGB(),
                            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else {
    fail("can't make a \(w)x\(h) bitmap")
  }
  ctx.setFillColor(.white)
  ctx.fill(CGRect(x: 0, y: 0, width: w, height: h))
  ctx.scaleBy(x: scale, y: scale)
  page.draw(with: .mediaBox, to: ctx)
  return (ctx.makeImage()!, w, h)
}

func writePPM(_ image: CGImage, _ w: Int, _ h: Int, _ path: String) {
  let rgba = image.dataProvider!.data! as Data
  let stride = image.bytesPerRow
  var out = Data("P6\n\(w) \(h)\n255\n".utf8)
  out.reserveCapacity(out.count + w * h * 3)
  rgba.withUnsafeBytes { (raw: UnsafeRawBufferPointer) in
    let p = raw.bindMemory(to: UInt8.self)
    var row = [UInt8](repeating: 0, count: w * 3)
    for y in 0..<h {
      let base = y * stride
      for x in 0..<w {
        row[x * 3] = p[base + x * 4]
        row[x * 3 + 1] = p[base + x * 4 + 1]
        row[x * 3 + 2] = p[base + x * 4 + 2]
      }
      out.append(contentsOf: row)
    }
  }
  do { try out.write(to: URL(fileURLWithPath: path)) } catch { fail("\(path): \(error.localizedDescription)") }
}

func writePNG(_ image: CGImage, _ path: String) {
  guard let dest = CGImageDestinationCreateWithURL(URL(fileURLWithPath: path) as CFURL, "public.png" as CFString, 1, nil) else {
    fail("\(path): can't be written")
  }
  CGImageDestinationAddImage(dest, image, nil)
  if !CGImageDestinationFinalize(dest) { fail("\(path): can't be written") }
}

func int(_ s: String) -> Int {
  guard let n = Int(s) else { fail("not a number: \(s)") }
  return n
}

func oneLine(_ s: String?) -> String {
  (s ?? "").split(whereSeparator: { $0.isWhitespace }).joined(separator: " ")
}

let args = Array(CommandLine.arguments.dropFirst())
guard let command = args.first, args.count >= 2 else { fail("usage: pdfkit info|render|text|links <pdf> …") }
let doc = open(args[1])

switch command {
case "info":
  print("pages \(doc.pageCount)")

case "render":
  guard args.count == 8 else { fail("usage: pdfkit render <pdf> <outdir> <stem> <dpi> <first> <last> <png|ppm>") }
  let outdir = args[2], stem = args[3], format = args[7]
  guard let dpi = Double(args[4]) else { fail("not a number: \(args[4])") }
  for n in stride(from: int(args[5]), through: int(args[6]), by: 1) {
    guard let page = doc.page(at: n - 1) else { fail("no page \(n)") }
    let (image, w, h) = rasterize(page, dpi: dpi)
    let path = "\(outdir)/\(stem)-p\(n).\(format)"
    if format == "ppm" { writePPM(image, w, h, path) } else { writePNG(image, path) }
  }

case "text":
  guard args.count == 4 else { fail("usage: pdfkit text <pdf> <first> <last>") }
  for n in stride(from: int(args[2]), through: int(args[3]), by: 1) {
    print(doc.page(at: n - 1)?.string ?? "", terminator: "\u{0C}")
  }

case "links":
  for n in stride(from: 1, through: doc.pageCount, by: 1) {
    guard let page = doc.page(at: n - 1) else { continue }
    for annotation in page.annotations where annotation.type == "Link" {
      var kind = "unresolved", target = "-"
      // destination and its page are both optional: an unresolved link has neither, and force-unwrapping crashes.
      if let url = annotation.url ?? (annotation.action as? PDFActionURL)?.url {
        kind = "uri"
        target = url.absoluteString
      } else if let destination = annotation.destination {
        if let to = destination.page {
          kind = "page"
          target = String(doc.index(for: to) + 1)
        }
      } else if let named = annotation.action as? PDFActionNamed {
        kind = "action"
        let names: [PDFActionNamedName: String] = [
          .nextPage: "NextPage", .previousPage: "PrevPage", .firstPage: "FirstPage", .lastPage: "LastPage",
          .goBack: "GoBack", .goForward: "GoForward", .goToPage: "GoToPage", .find: "Find", .print: "Print",
          .zoomIn: "ZoomIn", .zoomOut: "ZoomOut",
        ]
        target = names[named.name] ?? "named \(named.name.rawValue)"
      }
      let text = page.selection(for: annotation.bounds)?.string
      print("\(n)\t\(kind)\t\(target)\t\(oneLine(text))")
    }
  }

default:
  fail("unknown command \(command)")
}
