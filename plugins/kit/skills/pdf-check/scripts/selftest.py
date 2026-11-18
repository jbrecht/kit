#!/usr/bin/env python3
"""Checks that pdfcheck.py works here, on PDFs it writes itself.

  python3 -I selftest.py [--backend auto|poppler|pdfkit] [--keep DIR]

Prints PASS or FAIL for each check and exits 1 on any failure, 2 when no backend is available.
The fixtures: base.pdf (three pages, with a link to page 3 and two unresolved links), same.pdf
(the same pages written again, so the bytes differ but the pages don't) and changed.pdf (one line
on page 2 reworded).
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PDFCHECK = os.path.join(HERE, "pdfcheck.py")

LINES = {
    1: ["Page one of the fixture", "A plain line of text", "Visit the example site"],
    2: ["Page two of the fixture", "The quick brown fox jumps over the lazy dog", "Go to page three",
        "Broken link here", "Missing named destination"],
    3: ["Page three of the fixture", "The last page"],
}
CHANGED = ("The quick brown fox jumps over the lazy dog", "The quick brown cat naps beside the lazy dog")


def write_pdf(path, lines, stamp):
    """A minimal PDF: Helvetica text, one object per page and annotation, an Info dict that varies with stamp."""
    objs = {}
    pages = sorted(lines)
    page_ids = {n: 10 + 10 * n for n in pages}
    objs[1] = "<< /Type /Catalog /Pages 2 0 R >>"
    objs[2] = "<< /Type /Pages /Kids [%s] /Count %d >>" % (" ".join("%d 0 R" % page_ids[n] for n in pages), len(pages))
    objs[3] = "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
    objs[4] = "<< /Producer (pdf-check selftest) /CreationDate (D:%s) >>" % stamp
    # A Type 3 font names itself only in its descriptor's /FontName, as Chrome writes the macOS UI font.
    # No page uses it, so rendering is unchanged.
    objs[5] = ("<< /Type /Font /Subtype /Type3 /FontBBox [0 0 0 0] /FontMatrix [0.001 0 0 0.001 0 0] "
               "/CharProcs << >> /Encoding << /Differences [] >> /FirstChar 0 /LastChar 0 /Widths [0] "
               "/Resources << >> /FontDescriptor 6 0 R >>")
    objs[6] = ("<< /Type /FontDescriptor /FontName /AAAAAA+.SFNS-Regular /Flags 32 /FontBBox [0 0 0 0] "
               "/ItalicAngle 0 /Ascent 0 /Descent 0 /CapHeight 0 /StemV 0 >>")
    for n in pages:
        pid = page_ids[n]
        ops = ["BT /F1 14 Tf"]
        y = 720
        for text in lines[n]:
            ops.append("1 0 0 1 72 %d Tm (%s) Tj" % (y, text))
            y -= 40
        ops.append("ET")
        stream = "\n".join(ops)
        objs[pid + 1] = "<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream)
        annots = []
        if n == 1:  # a URI link on line 3
            objs[pid + 2] = ("<< /Type /Annot /Subtype /Link /Rect [72 635 260 655] /Border [0 0 0] "
                             "/A << /S /URI /URI (https://example.com/) >> >>")
            annots.append(pid + 2)
        if n == 2:  # line 3 goes to page 3; line 4 points at a missing object; line 5 at a missing name
            objs[pid + 2] = "<< /Type /Annot /Subtype /Link /Rect [72 635 220 655] /Border [0 0 0] /Dest [%d 0 R /XYZ 0 792 0] >>" % page_ids[pages[-1]]
            objs[pid + 3] = "<< /Type /Annot /Subtype /Link /Rect [72 595 220 615] /Border [0 0 0] /Dest [999 0 R /XYZ 0 792 0] >>"
            objs[pid + 4] = "<< /Type /Annot /Subtype /Link /Rect [72 555 260 575] /Border [0 0 0] /Dest /NoSuchName >>"
            annots += [pid + 2, pid + 3, pid + 4]
        objs[pid] = ("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> "
                     "/Contents %d 0 R%s >>" % (pid + 1, " /Annots [%s]" % " ".join("%d 0 R" % a for a in annots) if annots else ""))
    out = b"%PDF-1.4\n"
    offsets = {}
    for i in sorted(objs):
        offsets[i] = len(out)
        out += ("%d 0 obj\n%s\nendobj\n" % (i, objs[i])).encode("latin-1")
    size = max(objs) + 1
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % size
    for i in range(1, size):
        out += (b"%010d 00000 n \n" % offsets[i]) if i in offsets else b"0000000000 65535 f \n"
    out += b"trailer\n<< /Size %d /Root 1 0 R /Info 4 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (size, xref)
    with open(path, "wb") as f:
        f.write(out)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--backend", default="auto", choices=["auto", "poppler", "pdfkit"])
    p.add_argument("--keep", help="write the fixtures and outputs here and keep them")
    args = p.parse_args()
    work = args.keep or tempfile.mkdtemp(prefix="pdf-check-selftest-")
    os.makedirs(work, exist_ok=True)
    failures = []

    def pdfcheck(*argv):
        r = subprocess.run([sys.executable, "-I", PDFCHECK, "--backend", args.backend] + list(argv),
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
        return r.returncode, r.stdout

    def check(name, ok, output):
        print("%s  %s" % ("PASS" if ok else "FAIL", name))
        if not ok:
            failures.append(name)
            print("      " + output.strip().replace("\n", "\n      "))

    try:
        code, out = pdfcheck("doctor")
        print(out.strip() + "\n")
        if code != 0:
            return 2

        base, same, changed = (os.path.join(work, n) for n in ("base.pdf", "same.pdf", "changed.pdf"))
        write_pdf(base, LINES, "20260101000000Z")
        write_pdf(same, LINES, "20260202000000Z")
        edited = {n: [CHANGED[1] if t == CHANGED[0] else t for t in ls] for n, ls in LINES.items()}
        write_pdf(changed, edited, "20260101000000Z")

        pages_dir = os.path.join(work, "pages")
        code, out = pdfcheck("pages", base, "--out", pages_dir)
        pngs = [os.path.join(pages_dir, "base-p%d.png" % n) for n in (1, 2, 3)]
        ok = code == 0 and all(os.path.exists(f) and open(f, "rb").read(8) == b"\x89PNG\r\n\x1a\n" for f in pngs)
        check("pages writes a PNG of each of the 3 pages", ok, out)

        code, out = pdfcheck("pages", base, same, "--pages", "2-3", "--out", os.path.join(work, "range"))
        ok = code == 0 and sorted(os.listdir(os.path.join(work, "range"))) == [
            "base-p2.png", "base-p3.png", "same-p2.png", "same-p3.png"]
        check("pages --pages 2-3 renders just those pages, for each PDF", ok, out)

        code, out = pdfcheck("text", base)
        ok = code == 0 and all(("--- page %d ---" % n) in out for n in (1, 2, 3)) and "The last page" in out
        check("text prints each page's text", ok, out)

        code, out = pdfcheck("text", base, "--find", "jumps over the lazy")
        check("text --find puts the line on page 2", code == 0 and out.strip() == "page 2", out)

        code, out = pdfcheck("text", base, "--find", "not in the fixture")
        check("text --find exits 1 for text that isn't there", code == 1, out)

        code, out = pdfcheck("diff", base, same)
        check("diff finds no difference between two writes of the same pages",
              code == 0 and "identical (3 pages)" in out, out)

        diff_dir = os.path.join(work, "diff")
        code, out = pdfcheck("diff", base, changed, "--out", diff_dir)
        result = out.strip().splitlines()[-2 if "images of" in out else -1]
        ok = code == 1 and ": p2: " in result and "p1:" not in result and "p3:" not in result
        check("diff reports page 2, and only page 2, for the one-line change", ok, out)
        images = [os.path.join(diff_dir, "base-vs-changed-p2-%s.png" % s) for s in ("a", "b", "diff")]
        check("diff writes a, b and diff images of the changed page", all(map(os.path.exists, images)), out)

        short = os.path.join(work, "short.pdf")
        write_pdf(short, {n: LINES[n] for n in (1, 2)}, "20260101000000Z")
        code, out = pdfcheck("diff", base, short)
        check("diff reports a page-count change", code == 1 and "pages 3 vs 2; p3: only in a" in out, out)

        a_dir, b_dir = os.path.join(work, "a"), os.path.join(work, "b")
        for d, src in ((a_dir, same), (b_dir, base)):
            os.makedirs(d, exist_ok=True)
            shutil.copy(src, os.path.join(d, "doc.pdf"))
        shutil.copy(changed, os.path.join(b_dir, "extra.pdf"))
        code, out = pdfcheck("diff", a_dir, b_dir)
        check("diff of folders counts a PDF only one folder has",
              code == 1 and "doc.pdf: identical" in out and "extra.pdf: only in" in out and "2 files, 1 differ" in out, out)

        for d in (a_dir, b_dir):
            with open(os.path.join(d, "broken.pdf"), "wb") as f:
                f.write(b"not a PDF")
            shutil.copy(base, os.path.join(d, "later.pdf"))
        os.remove(os.path.join(b_dir, "extra.pdf"))
        code, out = pdfcheck("diff", a_dir, b_dir)
        ok = (code == 2 and "broken.pdf: error:" in out and "later.pdf: identical" in out
              and "3 files, 0 differ, 1 couldn't be compared" in out)
        check("diff of folders reports an unreadable PDF and still compares the rest", ok, out)

        code, out = pdfcheck("fonts", base)
        check("fonts names Helvetica", code == 0 and "Helvetica" in out, out)

        code, out = pdfcheck("--backend", "pdfkit", "fonts", base)  # the last --backend wins: the path without poppler
        check("fonts without poppler names a Type 3 font by its /FontName", code == 0 and ": .SFNS-Regular, Helvetica" in out, out)

        code, out = pdfcheck("links", base)
        if code == 2 and "links needs Swift/PDFKit" in out:
            print("SKIP  links (needs Swift/PDFKit, not available here)")
        else:
            ok = (code == 0 and "p1  https://example.com/" in out and "p2  page 3" in out
                  and "4 links, 2 unresolved" in out)
            check("links lists the page link and the URI, and survives two unresolved links", ok, out)
    finally:
        if not args.keep:
            shutil.rmtree(work, ignore_errors=True)

    print("\n%s" % ("all passed" if not failures else "%d failed" % len(failures)))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
