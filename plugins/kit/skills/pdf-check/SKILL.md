---
name: pdf-check
description: Checks what a PDF really looks like, with a script that renders pages to PNG, prints each page's text (which page a line lands on), lists link annotations and embedded fonts, and compares two PDFs page by page against a baseline. Works on a Mac with nothing installed (Swift/PDFKit), or with poppler. Use whenever you need to verify a PDF a change produces, or whether the change moved anything in it, rather than writing your own rendering script. Not for producing the PDF (the repo's extension says how), and not for editing, filling or merging PDFs.
---

# Checking PDF output

The Read tool shows a short PDF's pages to you, but it needs poppler for a page range or a PDF over 10 pages, and it can't compare two PDFs or give you an image to show the person. `sips` and `qlmanage` render only the first page. Use this skill's script instead of writing your own.

## The repo's notes

--- start of repo extension ---
!`cat "$(git rev-parse --show-toplevel 2>/dev/null || pwd)/.claude/kit/skills/pdf-check.md" 2>/dev/null || true`
--- end of repo extension ---

A repo's extension may have two headings: `## Producing the PDF` (how to build the PDF under test, and a baseline from `main`, with any ports, servers or flags) and `## Notes` (inputs known to be unstable, measured noise, what a past check caught). On facts about the repo the extension wins.

## The script

`pdfcheck.py` below means `${CLAUDE_PLUGIN_ROOT}/skills/pdf-check/scripts/pdfcheck.py`. Run it with `python3 -I`:

```bash
pdfcheck.py doctor                                # which backend runs here, and why
pdfcheck.py pages FILE.pdf... --out DIR [--dpi 100] [--pages 2-4]
                                                  # DIR/<stem>-p<N>.png for each page
pdfcheck.py text FILE.pdf [--pages 2-4]           # each page's text under "--- page N ---"
pdfcheck.py text FILE.pdf --find "a line"         # the pages that contain it; exits 1 if none
pdfcheck.py links FILE.pdf                        # each link: page, destination page or URL, its text
pdfcheck.py fonts FILE.pdf...                     # the fonts each PDF uses, subset prefixes dropped
pdfcheck.py diff A B [--out DIR] [--dpi 100]      # two PDFs, or two folders of same-named PDFs
```

- **Backends.** It uses poppler (`pdfinfo`, `pdftoppm`, `pdftotext`) when they're installed, and Swift/PDFKit on macOS otherwise; `--backend poppler|pdfkit` (or `PDF_CHECK_BACKEND`) forces one. With neither, as in a Linux cloud session without poppler, every command but `fonts` stops with an error that says what to install. Say so to the person rather than judging a PDF some other way. The Swift helper compiles once, in about two seconds, and is cached in the temp directory (`PDF_CHECK_CACHE` overrides it).
- **`diff`** renders both sides with the same backend and counts the pixels that differ on each page. It prints one line per PDF: `identical (3 pages)`, or what differs, such as `pages 3 vs 2`, `p3: only in a`, a page whose size changed, or a page's changed pixels, their share of the page and the pixel rows they span (`p2: 2479 px (0.27%), rows 142-161 of 1100`). With `--out`, it writes `<name>-p<N>-a.png`, `-b.png` and `-diff.png` (page A faded, changes in red) for each differing page. In folder mode, a PDF only one folder has counts as a difference, a PDF that can't be read is reported and the rest are still compared, and two empty folders are an error. It exits 0 when everything is identical, 1 on any difference and 2 when a PDF couldn't be compared.
- **`links`** needs PDFKit; poppler has no tool that lists link annotations. A link whose destination doesn't resolve shows as `UNRESOLVED`; it never crashes the listing.
- **`fonts`** uses poppler's `pdffonts` when installed, which also marks fonts that aren't embedded; otherwise it reads the `/BaseFont` and `/FontName` names straight from the file, which needs no backend and also lists a Type 3 font by its descriptor's `/FontName` (one without a descriptor still goes unlisted). Chrome's PDFs may show variable-font instances too, such as `.SFNS-Regular_wdth_opsz160000_GRAD_wght2580000` beside `.SFNS-Regular`. With poppler a Type 3 font may show as `[none]`; `--backend pdfkit` reads its name. A bundled font shows under its own name; a fallback shows as a system font instead.
- **Exit status:** 0 pass, 1 a difference or text not found, 2 an error.
- **To check the script works here**, run `python3 -I ${CLAUDE_PLUGIN_ROOT}/skills/pdf-check/scripts/selftest.py`. It writes its own PDFs and checks every command, including that `diff` finds a one-line change on the right page.

## The method

1. **A check has to be able to fail.** Don't judge one PDF alone. Render a baseline (the same input from `main`, or a control document) alongside the change and `diff` the two. If the check would pass with the fix reverted, it proves nothing.
2. **Render the baseline and the change back to back, in the same environment:** same machine, same backend, same fonts, same browser. Headless Chrome follows macOS's light or dark appearance, so force a light scheme (CDP `Emulation.setEmulatedMedia` with `prefers-color-scheme: light`), or the two sides won't match. Headless `--print-to-pdf` ignores `--force-dark-mode`, so it can't show what prints in dark mode.
3. **Measure the noise before calling a difference real.** Render the baseline twice and `diff` it with itself. Charts, diagrams and anything that shows the current date can change between two renders of the same input, and some pages show a few pixels of anti-aliasing noise. When the change differs by about as much as the baseline does from itself, it's noise: recapture both before deciding. Leave inputs that are never stable out of pixel-identity checks, and say you did.
4. **Look at the pages that differ**, in `diff`'s images or with `pages`, and check that the change is the one you expected, on the page you expected.
5. **Show the person you're working for.** An image you Read is shown only to you. Open it on their screen with `open -a Preview <png>` (macOS).
6. **Name what the check didn't cover.** A render through the script isn't a real Save as PDF from a browser's print dialog, and one backend's pixels aren't another's. Say "I haven't verified X" for whatever the PDFs you rendered don't prove.
