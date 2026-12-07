import argparse
import csv
import sys

# The formats csvtidy writes.
OUTPUT_FORMATS = {"csv": ",", "tsv": "\t"}
SPREADSHEETS = (".xlsx", ".xls", ".ods")


def tidy(rows):
    for row in rows:
        cells = [c.strip() for c in row]
        if any(cells):
            yield cells


def main(argv=None):
    ap = argparse.ArgumentParser(prog="csvtidy", description="Tidy a CSV file.")
    ap.add_argument("path", help="the CSV file to read")
    ap.add_argument("--to", choices=sorted(OUTPUT_FORMATS), default="csv", help="the format to write")
    a = ap.parse_args(argv)
    if a.path.lower().endswith(SPREADSHEETS):
        sys.exit("csvtidy reads CSV files only: save the spreadsheet as CSV first")
    with open(a.path, newline="", encoding="utf-8") as fh:
        out = csv.writer(sys.stdout, delimiter=OUTPUT_FORMATS[a.to])
        for row in tidy(csv.reader(fh)):
            out.writerow(row)


if __name__ == "__main__":
    main()
