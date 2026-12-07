**Reviewed:** commit 1b2ea3f, clean. I read `site/index.html` from source because the repo has no local server for `site/`. I read it as a developer or analyst who arrived from a search, hasn't used csvtidy, and is deciding whether to install it.

**First read** (as noted, before opening the code or voice guide)
- **What it is and who it's for:** a tool that cleans up CSV files for people who load data somewhere. It sounds like a command-line tool, but the page never says so. I only knew it was from my brief.
- **What it wants me to do next:** run `python3 -m csvtidy input.csv > tidy.csv`. It never tells me how to install it, so I don't know whether that command will work on my machine.
- **What I remember:** it trims cells and drops empty rows. It reads Excel files directly.
- **Where I slowed down or didn't believe it:**
  - "Effortlessly" in the heading made me skim.
  - "Trusted by thousands of data teams" didn't seem believable for a tool this small, with no names or numbers behind it.
  - "Click here" didn't tell me where the link goes. Docs? Install? Source?
- **Unknown words or names:** none.

**Findings**

*site/index.html*

1. **Blocker.** "Point it at a CSV file, or straight at an Excel workbook (.xlsx): no need to export first." (first paragraph under "What it reads and writes"). The code says the opposite. `csvtidy/__main__.py` exits on `.xlsx`, `.xls` and `.ods` files with "csvtidy reads CSV files only: save the spreadsheet as CSV first". This was one of the two things I remembered from the page. A reader who installs csvtidy for this reason will hit that error the first time they run it.
   Suggested: "Point it at a CSV file. To tidy a spreadsheet, save it as CSV first."
2. **Blocker.** "Trusted by thousands of data teams." (last paragraph). The repo extension's *Facts* section says no user count exists, so nothing supports this claim. It was also the line I didn't believe on first read.
   Suggested: drop the sentence.
3. **Should fix.** `<h1>Tidy CSV Files, Effortlessly</h1>`. This breaks two rules in `docs/voice.md`: "No 'seamless', 'powerful' or 'effortless'" and "Sentence case for headings and buttons". It also tells the reader nothing that the next line doesn't.
   Suggested: "Tidy messy CSV files from the command line"
4. **Should fix.** `<a href="https://example.invalid/docs">Click here</a>`. The link text means nothing read on its own. The address is a `.invalid` placeholder, so the link goes nowhere. Where it should point is for you to decide (see below).
5. **Should fix.** The "Get started" section gives a run command but no install step. On first read I couldn't tell what to do before running `python3 -m csvtidy`. If there's a way to install it (pip, a git clone), the page needs to say so. That's also under **Decisions for you**.
6. **Should fix (slot).** `<title>csvtidy</title>` and no `<meta name="description">`. In a search result, the title alone doesn't say what the page is to someone who hasn't heard of csvtidy, and there's no description to fill the snippet.
   Suggested title: "csvtidy: tidy messy CSV files from the command line". At 51 characters it fits within the usual 60.
7. **Nit (slot).** There's no `<meta name="viewport">`, so phones will lay the page out at desktop width and shrink it. I couldn't check this at 360px without a rendered page. Layout belongs to designer, but it affects whether the copy can be read where it shows.
8. **Nit.** "csvtidy trims every cell and drops empty rows, so your data is ready to load." "Ready to load" is stronger than what the tool does: it trims whitespace and removes blank rows. "Empty rows" is accurate, though: the code also drops rows that contain only whitespace.
   Suggested: "csvtidy trims the spaces around every cell and drops empty rows."

**Claims**
- **Traced:**
  - "trims every cell": `tidy()` calls `c.strip()` on each cell.
  - "drops empty rows": `tidy()` keeps a row only `if any(cells)`.
  - "writes CSV or TSV … with `--to`": `OUTPUT_FORMATS` and the `--to` argument.
  - `python3 -m csvtidy input.csv > tidy.csv`: `__main__.py` writes to stdout.
- **Stronger than its source:** "so your data is ready to load". The tool only trims cells and drops blank rows.
- **Contradicted:** "or straight at an Excel workbook (.xlsx): no need to export first". The spreadsheet check in `__main__.py` rejects these files.
- **Untraced, and the extension's *Facts* section says no such source exists:** "Trusted by thousands of data teams."

**Decisions for you**
- Where should the docs link point, and what should its text say? Right now it's `https://example.invalid/docs`.
- How does a reader install csvtidy? The README doesn't say either. If it isn't published anywhere, the page needs a different call to action.
- Do you want any social proof on the page at all? If so, it has to be something you can back up, like a GitHub star count or named users.

**Outside this read**
- `README.md` also leaves out an install step.
- `csvtidy/__main__.py` opens files as UTF-8 only. The page makes no claim about encodings, but a reader with a Latin-1 export will hit an error the page doesn't prepare them for.
