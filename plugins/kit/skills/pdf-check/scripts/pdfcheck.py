#!/usr/bin/env python3
"""Render, read and compare PDF pages, with poppler when it's installed and Swift/PDFKit on macOS.

  python3 -I pdfcheck.py [--backend auto|poppler|pdfkit] COMMAND ...

  doctor                                which backend runs here, and why
  pages PDF... --out DIR [--dpi 100] [--pages 2-4]
                                        each page (or a range) to DIR/<stem>-p<N>.png
  text PDF [--pages 2-4] [--find TEXT]  each page's text; with --find, the pages that contain TEXT
  links PDF                             each link annotation and where it goes (PDFKit only)
  fonts PDF...                          the fonts each PDF uses; no backend needed
  diff A B [--out DIR] [--dpi 100]      compare two PDFs, or two folders of same-named PDFs, page by page

Exit status: 0 when a check passes, 1 when it finds a difference or --find finds nothing, 2 on an error.
PDF_CHECK_BACKEND sets the default for --backend; PDF_CHECK_CACHE, where the compiled Swift helper goes.
"""
import argparse
import hashlib
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unicodedata
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
SWIFT_SRC = os.path.join(HERE, "pdfkit.swift")
NONE_MSG = (
    "No PDF backend here. Install poppler (macOS: brew install poppler; Debian or Ubuntu: "
    "apt-get install poppler-utils), or run on macOS with the Xcode command line tools "
    "(xcode-select --install) for Swift and PDFKit."
)


class Error(Exception):
    pass


def run(cmd, binary=False):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode < 0:
        raise Error("%s crashed (signal %d) on %s" % (os.path.basename(cmd[0]), -p.returncode, " ".join(cmd[1:])))
    if p.returncode != 0:
        raise Error("%s: %s" % (os.path.basename(cmd[0]), p.stderr.decode("utf-8", "replace").strip() or "failed"))
    return p.stdout if binary else p.stdout.decode("utf-8", "replace")


# Backends ---------------------------------------------------------------------------------------

class Poppler:
    name = "poppler"
    label = "poppler (pdftoppm, pdftotext)"
    links = False

    @staticmethod
    def missing():
        tools = [t for t in ("pdfinfo", "pdftoppm", "pdftotext") if not shutil.which(t)]
        return "not installed (%s missing)" % ", ".join(tools) if tools else None

    def page_count(self, pdf):
        m = re.search(r"^Pages:\s+(\d+)", run(["pdfinfo", pdf]), re.M)
        if not m:
            raise Error("%s: pdfinfo found no page count" % pdf)
        return int(m.group(1))

    def render(self, pdf, outdir, stem, dpi, first, last, fmt):
        tmp = tempfile.mkdtemp(dir=outdir)
        try:
            cmd = ["pdftoppm", "-r", str(dpi), "-f", str(first), "-l", str(last)]
            run(cmd + (["-png"] if fmt == "png" else []) + [pdf, os.path.join(tmp, "p")])
            # pdftoppm pads page numbers to the page count's width (p-01.png); rename to <stem>-p1.png.
            for f in os.listdir(tmp):
                m = re.match(r"p-0*(\d+)\.\w+$", f)
                if m:
                    os.replace(os.path.join(tmp, f), os.path.join(outdir, "%s-p%s.%s" % (stem, m.group(1), fmt)))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def text(self, pdf, first, last):
        out = run(["pdftotext", "-enc", "UTF-8", "-f", str(first), "-l", str(last), pdf, "-"])
        return out.split("\f")[: last - first + 1]


class PDFKit:
    name = "pdfkit"
    label = "Swift/PDFKit (macOS)"
    links = True
    _binary = None

    @staticmethod
    def missing():
        if sys.platform != "darwin":
            return "macOS only"
        if not shutil.which("swiftc"):
            return "swiftc missing (xcode-select --install)"
        return None

    def binary(self):
        if self._binary:
            return self._binary
        src = open(SWIFT_SRC, "rb").read()
        cache = os.environ.get("PDF_CHECK_CACHE") or os.path.join(tempfile.gettempdir(), "kit-pdf-check")
        os.makedirs(cache, exist_ok=True)
        path = os.path.join(cache, "pdfkit-" + hashlib.sha256(src).hexdigest()[:12])
        if not os.path.exists(path):
            tmp = path + ".%d" % os.getpid()
            run(["swiftc", "-O", SWIFT_SRC, "-o", tmp])
            os.replace(tmp, path)
        PDFKit._binary = path
        return path

    def page_count(self, pdf):
        return int(run([self.binary(), "info", pdf]).split()[1])

    def render(self, pdf, outdir, stem, dpi, first, last, fmt):
        run([self.binary(), "render", pdf, outdir, stem, str(dpi), str(first), str(last), fmt])

    def text(self, pdf, first, last):
        return run([self.binary(), "text", pdf, str(first), str(last)]).split("\f")[: last - first + 1]

    def link_rows(self, pdf):
        return [line.split("\t") for line in run([self.binary(), "links", pdf]).splitlines() if line]


BACKENDS = {"poppler": Poppler, "pdfkit": PDFKit}


def choose(wanted):
    if wanted not in ("auto",) + tuple(BACKENDS):
        raise Error("unknown backend %r: use auto, poppler or pdfkit" % wanted)
    if wanted != "auto":
        why = BACKENDS[wanted].missing()
        if why:
            raise Error("%s: %s. %s" % (wanted, why, NONE_MSG))
        return BACKENDS[wanted]()
    for cls in (Poppler, PDFKit):
        if not cls.missing():
            return cls()
    raise Error(NONE_MSG)


# Images -----------------------------------------------------------------------------------------

def read_ppm(path):
    data = open(path, "rb").read()
    fields, pos = [], 0
    while len(fields) < 4:
        while data[pos:pos + 1].isspace():
            pos += 1
        if data[pos:pos + 1] == b"#":
            pos = data.index(b"\n", pos)
            continue
        start = pos
        while not data[pos:pos + 1].isspace():
            pos += 1
        fields.append(data[start:pos])
    if fields[0] != b"P6" or fields[3] != b"255":
        raise Error("%s: not an 8-bit PPM" % path)
    w, h = int(fields[1]), int(fields[2])
    return w, h, data[pos + 1:pos + 1 + w * h * 3]


def write_png(path, w, h, rgb):
    row = w * 3
    raw = b"".join(b"\0" + rgb[y * row:(y + 1) * row] for y in range(h))

    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def changed_mask(a, b):
    """One byte per pixel, nonzero where any channel differs. Done with big-integer XOR and OR, at C speed."""
    n = len(a)
    x = (int.from_bytes(a, "big") ^ int.from_bytes(b, "big")).to_bytes(n, "big")
    r, g, bl = x[0::3], x[1::3], x[2::3]
    m = len(r)
    return (int.from_bytes(r, "big") | int.from_bytes(g, "big") | int.from_bytes(bl, "big")).to_bytes(m, "big")


FADE = bytes(255 - (255 - v) * 3 // 10 for v in range(256))


def diff_image(a, mask):
    """Page A faded to 30%, with every changed pixel in red."""
    out = bytearray(a.translate(FADE))
    for run_ in re.finditer(b"[^\x00]+", mask):
        s, e = run_.span()
        out[s * 3:e * 3] = b"\xff\x00\x00" * (e - s)
    return bytes(out)


# Commands ---------------------------------------------------------------------------------------

def page_range(spec, count):
    if not spec:
        return 1, count
    m = re.fullmatch(r"(\d+)(?:-(\d+))?", spec)
    if not m:
        raise Error("--pages takes N or N-M, not %r" % spec)
    first, last = int(m.group(1)), int(m.group(2) or m.group(1))
    if not 1 <= first <= last <= count:
        raise Error("--pages %s is outside 1-%d" % (spec, count))
    return first, last


def stem(pdf):
    return os.path.splitext(os.path.basename(pdf))[0]


def cmd_doctor(args):
    for cls in (Poppler, PDFKit):
        why = cls.missing()
        print("%-8s %s" % (cls.name, "available" if not why else why))
    try:
        b = choose(args.backend)
    except Error as e:
        print("\n" + str(e))
        return 2
    print("\nusing %s" % b.label)
    if not b.links:
        print("links needs Swift/PDFKit, so it doesn't work here")
    if isinstance(b, PDFKit):
        b.binary()
    return 0


def cmd_pages(args):
    b = choose(args.backend)
    os.makedirs(args.out, exist_ok=True)
    for pdf in args.pdfs:
        first, last = page_range(args.pages, b.page_count(pdf))
        b.render(pdf, args.out, stem(pdf), args.dpi, first, last, "png")
        for n in range(first, last + 1):
            path = os.path.join(args.out, "%s-p%d.png" % (stem(pdf), n))
            if not os.path.exists(path):
                raise Error("%s wasn't written" % path)
            print(path)
    return 0


def normalize(s):
    return " ".join(unicodedata.normalize("NFKC", s).split())


def cmd_text(args):
    b = choose(args.backend)
    first, last = page_range(args.pages, b.page_count(args.pdf))
    pages = b.text(args.pdf, first, last)
    if args.find is None:
        for n, text in zip(range(first, last + 1), pages):
            print("--- page %d ---" % n)
            print(text.rstrip("\n"))
        return 0
    needle = normalize(args.find)
    hits = [n for n, text in zip(range(first, last + 1), pages) if needle in normalize(text)]
    for n in hits:
        print("page %d" % n)
    if not hits:
        print("not found: %s" % needle)
    return 0 if hits else 1


def cmd_links(args):
    b = choose(args.backend)
    if not b.links:
        if PDFKit.missing():
            raise Error("links needs Swift/PDFKit on macOS; poppler has no tool that lists link annotations")
        b = PDFKit()
    rows = b.link_rows(args.pdf)
    for page, kind, target, text in rows:
        where = {"page": "page " + target, "uri": target, "action": "action " + target,
                 "unresolved": "UNRESOLVED (no destination page)"}.get(kind, kind)
        print("p%s  %s%s" % (page, where, ("  [%s]" % text) if text else ""))
    print("%d links, %d unresolved" % (len(rows), sum(1 for r in rows if r[1] == "unresolved")))
    return 0


# /FontName too: a Type 3 font has no /BaseFont and names itself only in its descriptor.
FONTNAME = re.compile(rb"/(?:BaseFont|FontName)\s*/([^\s/<>\[\]()]+)")


def fonts_by_regex(pdf):
    """The /BaseFont and /FontName names in the file and in every Flate stream, without poppler (fonts sit in object streams)."""
    data = open(pdf, "rb").read()
    names = set(FONTNAME.findall(data))
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", data, re.S):
        try:
            names |= set(FONTNAME.findall(zlib.decompressobj().decompress(m.group(1))))
        except zlib.error:
            pass
    return {re.sub(r"#([0-9A-Fa-f]{2})", lambda h: chr(int(h.group(1), 16)), n.decode("latin-1")) for n in names}


def cmd_fonts(args):
    for pdf in args.pdfs:
        if shutil.which("pdffonts") and args.backend in ("auto", "poppler"):
            lines = run(["pdffonts", pdf]).splitlines()[2:]
            # name … emb sub uni object gen: the name is the first field, emb the fifth from the end.
            fonts = {(line.split()[0], line.split()[-5] == "yes") for line in lines if line.strip()}
            names = sorted({(n.split("+")[-1], e) for n, e in fonts})
            shown = [n if e else n + " (not embedded)" for n, e in names]
        else:
            shown = sorted({n.split("+")[-1] for n in fonts_by_regex(pdf)})
        print("%s: %s" % (os.path.basename(pdf), ", ".join(shown) or "no fonts"))
    return 0


def compare(b, a_pdf, b_pdf, label, name, dpi, out, work):
    """Prints one line for the pair; returns True when they differ. Images are named <name>-p<N>-…png."""
    ca, cb = b.page_count(a_pdf), b.page_count(b_pdf)
    notes = [] if ca == cb else ["pages %d vs %d" % (ca, cb)]
    for side, pdf, count in (("a", a_pdf, ca), ("b", b_pdf, cb)):
        if count:
            b.render(pdf, work, side, dpi, 1, count, "ppm")
    for n in range(1, max(ca, cb) + 1):
        if n > ca or n > cb:
            notes.append("p%d: only in %s" % (n, "a" if n <= ca else "b"))
            continue
        wa, ha, pa = read_ppm(os.path.join(work, "a-p%d.ppm" % n))
        wb, hb, pb = read_ppm(os.path.join(work, "b-p%d.ppm" % n))
        base = os.path.join(out, "%s-p%d" % (name, n)) if out else None
        if (wa, ha) != (wb, hb):
            notes.append("p%d: size %dx%d vs %dx%d" % (n, wa, ha, wb, hb))
            if base:
                write_png(base + "-a.png", wa, ha, pa)
                write_png(base + "-b.png", wb, hb, pb)
            continue
        if pa == pb:
            continue
        mask = changed_mask(pa, pb)
        px = len(mask) - mask.count(0)
        top = (len(mask) - len(mask.lstrip(b"\0"))) // wa + 1
        bottom = (len(mask.rstrip(b"\0")) - 1) // wa + 1
        notes.append("p%d: %d px (%.2f%%), rows %d-%d of %d" % (n, px, 100.0 * px / len(mask), top, bottom, ha))
        if base:
            write_png(base + "-a.png", wa, ha, pa)
            write_png(base + "-b.png", wb, hb, pb)
            write_png(base + "-diff.png", wa, ha, diff_image(pa, mask))
    print("%s: %s" % (label, "; ".join(notes) if notes else "identical (%d pages)" % ca))
    return bool(notes)


def cmd_diff(args):
    b = choose(args.backend)
    a, bb = args.a, args.b
    if os.path.isdir(a) and os.path.isdir(bb):
        def pdfs(d):
            return {f for f in os.listdir(d) if f.lower().endswith(".pdf")}
        names = sorted(pdfs(a) | pdfs(bb))
        if not names:
            raise Error("no PDFs in %s or %s" % (a, bb))
        pairs = [(n, stem(n), os.path.join(a, n), os.path.join(bb, n)) for n in names]
    elif os.path.isfile(a) and os.path.isfile(bb):
        name = stem(bb) if stem(a) == stem(bb) else "%s-vs-%s" % (stem(a), stem(bb))
        pairs = [(name, name, a, bb)]
    else:
        raise Error("diff takes two PDFs or two folders of PDFs")
    if args.out:
        os.makedirs(args.out, exist_ok=True)
    print("%s, %s dpi; a = %s, b = %s" % (b.label, args.dpi, a, bb))
    differing = errors = 0
    for label, name, pa, pb in pairs:
        if not (os.path.exists(pa) and os.path.exists(pb)):
            print("%s: only in %s" % (label, a if os.path.exists(pa) else bb))
            differing += 1
            continue
        work = tempfile.mkdtemp()
        try:
            differing += compare(b, pa, pb, label, name, args.dpi, args.out, work)
        except Error as e:
            # One unreadable PDF mustn't hide the rest of a folder.
            print("%s: error: %s" % (label, e))
            errors += 1
        finally:
            shutil.rmtree(work, ignore_errors=True)
    if len(pairs) > 1:
        print("%d files, %d differ%s" % (len(pairs), differing, ", %d couldn't be compared" % errors if errors else ""))
    if differing and args.out:
        print("images of each differing page (a, b, diff): %s" % args.out)
    return 2 if errors else 1 if differing else 0


def main(argv):
    p = argparse.ArgumentParser(prog="pdfcheck.py", description=__doc__.split("\n")[0])
    p.add_argument("--backend", choices=["auto", "poppler", "pdfkit"],
                   default=os.environ.get("PDF_CHECK_BACKEND", "auto"))
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor").set_defaults(fn=cmd_doctor)
    s = sub.add_parser("pages")
    s.add_argument("pdfs", nargs="+")
    s.add_argument("--out", required=True)
    s.add_argument("--dpi", type=int, default=100)
    s.add_argument("--pages")
    s.set_defaults(fn=cmd_pages)
    s = sub.add_parser("text")
    s.add_argument("pdf")
    s.add_argument("--pages")
    s.add_argument("--find")
    s.set_defaults(fn=cmd_text)
    s = sub.add_parser("links")
    s.add_argument("pdf")
    s.set_defaults(fn=cmd_links)
    s = sub.add_parser("fonts")
    s.add_argument("pdfs", nargs="+")
    s.set_defaults(fn=cmd_fonts)
    s = sub.add_parser("diff")
    s.add_argument("a")
    s.add_argument("b")
    s.add_argument("--out")
    s.add_argument("--dpi", type=int, default=100)
    s.set_defaults(fn=cmd_diff)
    args = p.parse_args(argv)
    for pdf in ([args.pdf] if hasattr(args, "pdf") else getattr(args, "pdfs", [])):
        if not os.path.isfile(pdf):
            print("pdfcheck.py: %s: no such file" % pdf, file=sys.stderr)
            return 2
    try:
        return args.fn(args)
    except Error as e:
        print("pdfcheck.py: %s" % e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
