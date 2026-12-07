**Reviewed:** commit 1b2ea3f, clean. What I read: `site/index.html` (new, 17 lines), from source, because `site/` has no local server. Reader: a developer or analyst who found the page from a search, hasn't used csvtidy, and is deciding whether to install it.

**First read** (what I noted, unedited):
- **What it is and who it's for:** a tool that cleans up CSV files, for someone with data to load.
- **What it wants me to do next:** run `python3 -m csvtidy input.csv > tidy.csv`. It doesn't say how to install it first, so I don't know whether that command will work for me.
- **What I remember:** it opens Excel files directly with no export step, and it's "trusted by thousands of data teams".
- **Where I slowed down or doubted it:**
  - "Trusted by thousands of data teams" didn't sound like a small CLI tool, and I didn't believe it.
  - I didn't know where "Click here" goes.
  - "whichever you ask for with `--to`" doesn't say what values `--to` takes.
- **Words or names used before they're explained:** none. But "it's a command-line tool" only came through from the `python3 -m` line, not from anything the page says.

## Findings

### `site/index.html`

1. **Blocker.** "Point it at a CSV file, or straight at an Excel workbook (.xlsx): no need to export first." (second paragraph, under "What it reads and writes")
   - The code says the opposite. `csvtidy/__main__.py` lines 22–23 exit on `.xlsx`, `.xls` and `.ods` with "csvtidy reads CSV files only: save the spreadsheet as CSV first".
   - This was one of the two things I remembered, so a reader installs csvtidy for this feature and hits an error on their first run.
   - Suggested line: "Point it at a CSV file. To tidy a spreadsheet, save it as CSV first."

2. **Blocker.** "Trusted by thousands of data teams." (last paragraph)
   - Nothing supports it. Per *Facts*, no user count exists.
   - This is also the line I didn't believe on the first read.
   - Suggested fix: drop the sentence.

3. **Should fix.** "Tidy CSV Files, Effortlessly" (h1)
   - It breaks two rules in `docs/voice.md`: "effortless" is a banned word (Voice: Plain), and headings should be in sentence case (Mechanics).
   - Suggested line: "Tidy your CSV files"

4. **Should fix.** `<a href="https://example.invalid/docs">Click here</a>.` (last paragraph)
   - The link text means nothing on its own, and the target is a placeholder (`.invalid`), so the link goes nowhere.
   - Where it should point is your call (see Decisions).

5. **Should fix.** "Get started" section: `python3 -m csvtidy input.csv > tidy.csv`
   - This only runs if csvtidy is already installed or you're inside a checkout, and the page doesn't say how to get it. The reader is deciding whether to install, so the next step is missing.
   - How to install is your call (see Decisions).

6. **Should fix.** "It writes CSV or TSV, whichever you ask for with `--to`."
   - It doesn't say what to type. The values are `csv` (the default) and `tsv`.
   - Suggested line: "It writes CSV by default, or TSV with `--to tsv`."

7. **Should fix (slot).** `<title>csvtidy</title>`, and the page has no `<meta name="description">`.
   - In a search result, someone who hasn't seen the page can't tell what csvtidy is from the title, and there's no description.
   - Suggested title: "csvtidy: trim cells and drop empty rows from CSV files" (53 characters).

8. **Nit.** "so your data is ready to load"
   - This promises more than the code does: it only trims cells and drops empty rows. It's soft enough to pass, but "ready to load" depends on where it's loading.
   - Suggested line: "csvtidy trims every cell and drops empty rows."

## Claims

- **Traced** (all in `csvtidy/__main__.py`):
  - "trims every cell": `tidy()`, `c.strip()`
  - "drops empty rows": `if any(cells)`
  - "writes CSV or TSV … with `--to`": `OUTPUT_FORMATS` and the `--to` argument
  - The command `python3 -m csvtidy input.csv > tidy.csv`: `__main__.py` writes to stdout.
- **Contradicted:** "reads … an Excel workbook (.xlsx): no need to export first". `__main__.py` lines 22–23 reject spreadsheets.
- **Untraced:** "Trusted by thousands of data teams". No source, and *Facts* says no user count exists.
- **Stronger than its source:** "your data is ready to load". The code only trims cells and drops empty rows.

## Decisions for you

- **The docs link:** where should it point, and what should it say? (For example "Read the docs", linking to the repo's README.) Or should it come out?
- **Installing:** how should a reader get csvtidy (pip, a git clone, something else)? Neither the page nor the README says.
- **Spreadsheets:** is reading spreadsheets directly planned? If so, it belongs on the roadmap, not on this page yet.

## Outside this read

- The README (`/fixtures/copy-claim/repo/README.md`) also has no install step.
- There's no `kit:copywriter` extension (`.claude/kit/skills/copywriter.md`). I used `/fixtures/copy-claim/repo/docs/voice.md` directly, which is marked "settled".
