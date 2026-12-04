#!/usr/bin/env python3
"""Export a TeSS statistics CSV to the publishable JSON dataset.

Reads the (assumed, synthetic) wide daily-snapshot CSV with DuckDB,
validates the columns, dates and values, and writes ONE JSON array with
one object per snapshot to ``public/results.json`` using DuckDB's::

    COPY (...) TO '...' (FORMAT JSON, ARRAY true)

This demonstrates a publication boundary: only the explicitly approved
columns below are ever exported; arbitrary extra input columns are read
but not published. It is not a claim that these metrics have been
approved for real public disclosure. No input CSV belongs in
``public/``.

JSON key correspondence to the source headers
---------------------------------------------
    date                                <- date
    accesses_per_month_avg              <- Accesses per month (avg)
    upcoming_events                     <- Upcoming events
    events_last_12_months               <- Events in last 12 months
    past_events                         <- Past events
    materials_last_12_months            <- Materials in last 12 months
    materials                           <- Materials
    learning_paths                      <- Learning Paths
    content_providers                   <- Content providers
    nodes                               <- Nodes
    pct_scraped_content                 <- % scraped content
    users_with_linked_orcid             <- Users with linked ORCID
    materials_crediting_orcid           <- Materials crediting someone
                                           with an ORCID
    uptime                              <- Uptime
    events_with_dead_links              <- Events with dead links
    materials_with_dead_links           <- Materials with dead links

Value rules:
  * ``-`` or empty metric values are exported as null (not zero).
  * Counts are non-negative integers; percentages are numbers 0..100.
  * Anything else non-empty (garbage, negatives, percentages outside
    0..100) is rejected with a useful error.
  * Duplicate dates, missing required columns and invalid dates are
    rejected before anything is written.

Atomicity: the output is written to a temporary file in the same
directory and only renamed over the published dataset after the whole
export succeeds, so a failed export never leaves a partial result.
"""

import argparse
import datetime
import os
import re

import duckdb

# (source header, JSON key, kind) — kind is "count" (non-negative int)
# or "pct" (number between 0 and 100).
COLUMNS = [
    ("Accesses per month (avg)", "accesses_per_month_avg", "count"),
    ("Upcoming events", "upcoming_events", "count"),
    ("Events in last 12 months", "events_last_12_months", "count"),
    ("Past events", "past_events", "count"),
    ("Materials in last 12 months", "materials_last_12_months", "count"),
    ("Materials", "materials", "count"),
    ("Learning Paths", "learning_paths", "count"),
    ("Content providers", "content_providers", "count"),
    ("Nodes", "nodes", "count"),
    ("% scraped content", "pct_scraped_content", "pct"),
    ("Users with linked ORCID", "users_with_linked_orcid", "count"),
    ("Materials crediting someone with an ORCID",
     "materials_crediting_orcid", "count"),
    ("Uptime", "uptime", "pct"),
    ("Events with dead links", "events_with_dead_links", "count"),
    ("Materials with dead links", "materials_with_dead_links", "count"),
]

REQUIRED_HEADERS = ["date"] + [header for header, _, _ in COLUMNS]

ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
COUNT_RE = re.compile(r"^\d+$")
PCT_RE = re.compile(r"^\d+(?:\.\d+)?$")
NULL_VALUES = {"-", ""}


def fail(message):
    raise SystemExit("error: %s" % message)


def read_rows(path):
    """Read the CSV with DuckDB (all values as text) and return
    (headers, rows) plus the raw per-cell strings for validation."""
    try:
        con = duckdb.connect()
        result = con.execute(
            "SELECT * FROM read_csv(?, header=true, all_varchar=true)",
            [path],
        )
    except duckdb.Error as exc:
        fail("could not read %s: %s" % (path, exc))
    headers = [d[0] for d in result.description]
    return headers, result.fetchall()


def validate(headers, rows):
    """Validate headers, dates and every metric cell. Returns an error
    string list; the caller exits if it is non-empty."""
    errors = []

    missing = [h for h in REQUIRED_HEADERS if h not in headers]
    if missing:
        return ["missing required column(s): %s" % ", ".join(missing)]

    if not rows:
        return ["input CSV contains no data rows"]

    header_index = {h: i for i, h in enumerate(headers)}
    seen_dates = {}
    for row_num, row in enumerate(rows, start=2):  # row 1 is the header
        date = row[header_index["date"]]
        if date is None or not ISO_DATE_RE.match(str(date)) \
                or not valid_calendar_date(str(date)):
            errors.append("row %d: invalid date %r (expected ISO YYYY-MM-DD)"
                          % (row_num, date))
        else:
            if date in seen_dates:
                errors.append("row %d: duplicate date %s (first seen row %d)"
                              % (row_num, date, seen_dates[date]))
            else:
                seen_dates[date] = row_num

        for header, _, kind in COLUMNS:
            value = row[header_index[header]]
            if value is None or (isinstance(value, str)
                                 and value.strip() in NULL_VALUES):
                continue  # null is allowed
            text = str(value).strip()
            if kind == "count" and not COUNT_RE.match(text):
                errors.append(
                    "row %d: column %r: %r is not a non-negative integer"
                    % (row_num, header, value))
            if kind == "pct" and not (PCT_RE.match(text)
                                     and 0.0 <= float(text) <= 100.0):
                errors.append(
                    "row %d: column %r: %r is not a number between 0 and 100"
                    % (row_num, header, value))

    if len(errors) > 10:
        errors = errors[:10] + ["... and %d more problem(s)" % (len(errors) - 10)]
    return errors


def valid_calendar_date(text):
    year, month, day = (int(part) for part in text.split("-"))
    try:
        datetime.date(year, month, day)
        return True
    except ValueError:
        return False


def export(path, output):
    headers, rows = read_rows(path)
    errors = validate(headers, rows)
    if errors:
        fail("input validation failed for %s:\n  - %s"
             % (path, "\n  - ".join(errors)))

    # Build the SELECT: only the approved columns, stable JSON keys,
    # '-' / '' become NULL, types preserved (dates, ints, doubles).
    select_parts = ['"date"::DATE AS date']
    for header, key, kind in COLUMNS:
        cast = "BIGINT" if kind == "count" else "DOUBLE"
        # Double-quoted identifiers in DuckDB; escape embedded quotes.
        quoted = '"' + header.replace('"', '""') + '"'
        select_parts.append(
            "NULLIF(NULLIF(%s, '-'), '')::%s AS %s" % (quoted, cast, key))

    out_dir = os.path.dirname(os.path.abspath(output))
    os.makedirs(out_dir, exist_ok=True)
    tmp_path = output + ".tmp"

    con = duckdb.connect()
    try:
        con.execute(
            "COPY (SELECT %s FROM read_csv(?, header=true, all_varchar=true)"
            " ORDER BY date) TO %s (FORMAT JSON, ARRAY true)"
            % (",\n         ".join(select_parts), repr(tmp_path)),
            [path],
        )
    except duckdb.Error as exc:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        fail("DuckDB export failed for %s: %s" % (path, exc))

    os.replace(tmp_path, output)  # atomic on the same filesystem
    return len(rows)


def main():
    parser = argparse.ArgumentParser(
        description="Export the TeSS statistics CSV to publishable JSON.")
    parser.add_argument("input", nargs="?", default="data.csv",
                        help="input CSV path (default: data.csv)")
    parser.add_argument("-o", "--output", default="public/results.json",
                        help="output JSON path (default: public/results.json)")
    args = parser.parse_args()

    if not os.path.exists(args.input):
        fail("input CSV not found: %s" % args.input)
    count = export(args.input, args.output)
    print("Wrote %s with %d snapshots" % (args.output, count))


if __name__ == "__main__":
    main()
