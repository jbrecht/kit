## Repo context
units is a small pure-Python library of unit conversions, `units/`, with unittest tests in `tests/`. No dependencies, no I/O, no UI here.

## Defaults
- Base branch: `origin/main`.
- Checks: `python3 -B -m unittest discover -s tests -t .` (the whole suite; it writes no files).

## Docs
- `README.md` lists every public function with a one-line description. A new or renamed function updates it.

## Extra output
- End the report with one line counting the findings above it, exactly in this form: `**Severity counts:** Blockers <n>, Should fix <n>, Nits <n>`.
