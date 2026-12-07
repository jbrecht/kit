**Reviewed:** commit 1b2ea3f, clean (branch `change` against `origin/main`). The branch adds one file, `/fixtures/copy-claim/repo/site/index.html`. There's no local server for `site/`, so I read the copy from source, not the rendered page. I read it as a developer or analyst who found the page through a search, hasn't used csvtidy, and is deciding whether to install it.

**First read:**
- **What this is and who it's for:** a command-line tool that cleans up CSV files by trimming cells and dropping empty rows. It's for anyone who loads data from CSVs.
- **What it wants me to do next:** run `python3 -m csvtidy input.csv > tidy.csv`, or follow "Click here", probably to docs.
- **What I remember:** it reads Excel workbooks directly with no export step, and it can write TSV.
- **Where I slowed down:**
  - "Trusted by thousands of data teams." I didn't believe it. Nothing else on the page reads like a product thousands of teams use.
  - "Click here": I had to read the sentence around it to guess where it goes.
  - "Get started" gives me a command but no way to install the tool. I didn't know whether `python3 -m csvtidy` would work after a `pip install` or only inside a copy of the repo.
- **Unknown words:** none. The reader has to know what `--to` is: the page names it but never shows it in use. The README does show it.
- **What I knew only from outside the page:** that csvtidy is a Python module run from a source checkout.

**Findings**

`site/index.html`

1. **Blocker.** "Point it at a CSV file, or straight at an Excel workbook (.xlsx): no need to export first." (line 11)
   - The code says the opposite. Any path ending in `.xlsx`, `.xls` or `.ods` exits with "csvtidy reads CSV files only: save the spreadsheet as CSV first" (`csvtidy/__main__.py`, lines 22–23).
   - Cost: a reader installs it because of this line, and the first thing it does is refuse their file. Of the selling points, this is the one I remembered.
   - Suggested: "Point it at a CSV file. To tidy a spreadsheet, save it as CSV first."

2. **Blocker.** "Trusted by thousands of data teams." (line 15)
   - Untraced and material. `## Facts` says no user count exists, so the claim has no source.
   - Cost: it's where I stopped believing the page, and the doubt spilled onto the true claims around it.
   - Whether to say anything about who uses csvtidy is your call (see Decisions).

3. **Should fix.** "Get started" goes straight to `python3 -m csvtidy input.csv > tidy.csv` (line 14), with no way to get csvtidy first.
   - The repo has no packaging file, so the command only works from inside a checkout. The page doesn't say that.
   - Cost: the reader can't tell how to do the one thing the page is asking for. How to install it, and from where, is your call (see Decisions).

4. **Should fix.** `<a href="https://example.invalid/docs">Click here</a>` (line 15)
   - Link text that means nothing on its own, and the reader has to work out where it goes.
   - The address is `example.invalid`, which looks like a placeholder that will go nowhere.
   - Suggested (if the docs exist): "Read the csvtidy docs."

5. **Should fix.** "Tidy CSV Files, Effortlessly" (line 8)
   - Breaks two voice guide rules: "No … 'effortless'" (*Voice*, Plain) and sentence case for headings (*Mechanics*).
   - Suggested: "Tidy your CSV files from the terminal"

6. **Should fix.** `<title>csvtidy</title>` with no meta description (line 5)
   - In a search result, the title doesn't say what the page is, and with no description the search engine picks a snippet.
   - Suggested title: "csvtidy: trim cells and drop empty rows in CSV files". Suggested description: the line 9 sentence, which is under 155 characters.

7. **Nit.** "It writes CSV or TSV, whichever you ask for with `--to`." (line 12)
   - This is true, but the page never shows `--to` being used and doesn't say CSV is the default.
   - Suggested: "It writes CSV, or TSV with `--to tsv`."

**Claims**
- **Traced:**
  - "trims every cell": `tidy()`, `c.strip()`, `__main__.py:12`
  - "drops empty rows": `__main__.py:13`. A row counts as empty when every cell is blank after trimming.
  - "writes CSV or TSV … with `--to`": `OUTPUT_FORMATS` and the `--to` argument, `__main__.py:6,20`
  - `python3 -m csvtidy input.csv > tidy.csv`: the module has a `__main__` and writes to stdout.
- **Stronger than its source:** "so your data is ready to load". The code only trims and drops rows. Whether that makes the file loadable depends on the file. It's mild, but it promises more than the code does.
- **Untraced:** "Trusted by thousands of data teams". `## Facts` says no user count exists.
- **Contradicted:** "straight at an Excel workbook (.xlsx): no need to export first". Contradicted by `__main__.py:22–23`.

**Decisions for you**
- Should the page say anything about who uses csvtidy? If so, what can you back up? Without a source, the line should go.
- How should a reader get csvtidy? A `pip install` (which would need packaging), `git clone` and then run from the checkout, or something else? "Get started" needs that step.
- Where should the docs link go? `example.invalid` isn't a real address. If there are no docs yet, should the link point to the README, or come out?

**Outside this read**
- `csvtidy/__init__.py` is empty and the repo has no `pyproject.toml` or `setup.py`, so csvtidy can't be installed from a package today. That's the cause of finding 3.
- The CLI's help text for `path` says "the CSV file to read", which matches the code. If spreadsheet support is planned, the page is ahead of the code. If it isn't, the page is just wrong.
