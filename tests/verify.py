#!/usr/bin/env python3
"""Offline verification for the TeSS dashboard prototype.

Every expectation here is derived INDEPENDENTLY from the input CSV using
only the Python standard library (csv, json, datetime, subprocess) — the
DuckDB exporter is treated as a black box and is re-run in a sandboxed
temp directory for the failure tests.

Run:  python3 tests/verify.py
"""

import csv
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CSV_PATH = os.path.join(ROOT, "data.csv")
PUBLISHED = os.path.join(ROOT, "public", "results.json")
EXTRACT = os.path.join(ROOT, "extract.py")

ALLOWED_KEYS = {
    "date", "accesses_per_month_avg", "upcoming_events",
    "events_last_12_months", "past_events", "materials_last_12_months",
    "materials", "learning_paths", "content_providers", "nodes",
    "pct_scraped_content", "users_with_linked_orcid",
    "materials_crediting_orcid", "uptime", "events_with_dead_links",
    "materials_with_dead_links",
}
COUNT_KEYS = ALLOWED_KEYS - {"date", "uptime", "pct_scraped_content"}

PASS = []
FAIL = []


def check(name, condition, detail=""):
    (PASS if condition else FAIL).append(name + ((" — " + detail) if detail and not condition else ""))
    print(("  ok  " if condition else "  FAIL") + "  " + name
          + ("" if condition else "  [" + detail + "]"))


def read_csv_independently():
    with open(CSV_PATH, newline="") as handle:
        reader = csv.DictReader(handle)
        return reader.fieldnames, [dict(row) for row in reader]


def to_number(cell):
    """Independent CSV cell -> JSON value conversion ('-'/'' -> None)."""
    text = (cell or "").strip()
    if text in ("-", ""):
        return None
    if "." in text:
        return float(text)
    return int(text)


def csv_rows_to_records(headers, rows):
    key_map = {
        "Accesses per month (avg)": "accesses_per_month_avg",
        "Upcoming events": "upcoming_events",
        "Events in last 12 months": "events_last_12_months",
        "Past events": "past_events",
        "Materials in last 12 months": "materials_last_12_months",
        "Materials": "materials",
        "Learning Paths": "learning_paths",
        "Content providers": "content_providers",
        "Nodes": "nodes",
        "% scraped content": "pct_scraped_content",
        "Users with linked ORCID": "users_with_linked_orcid",
        "Materials crediting someone with an ORCID": "materials_crediting_orcid",
        "Uptime": "uptime",
        "Events with dead links": "events_with_dead_links",
        "Materials with dead links": "materials_with_dead_links",
    }
    records = []
    for row in rows:
        rec = {"date": row["date"]}
        for header, key in key_map.items():
            rec[key] = to_number(row[header])
        records.append(rec)
    return records


def check_csv_and_json():
    print("== data.csv vs public/results.json (independent stdlib reads) ==")
    headers, rows = read_csv_independently()
    published = json.load(open(PUBLISHED))

    check("CSV header is the 16 assumed columns",
          len(headers) == 16 and all(h in headers
                                     for h in ["date", "Nodes", "% scraped content"]))

    n = len(rows)
    check("snapshot count >= 18 months of daily rows", n >= 540, "n=%d" % n)
    check("published record count matches CSV rows", len(published) == n,
          "json=%d csv=%d" % (len(published), n))

    dates = [r["date"] for r in rows]
    first = datetime.date.fromisoformat(dates[0])
    last = datetime.date.fromisoformat(dates[-1])
    contiguous = all(
        datetime.date.fromisoformat(d) == first + datetime.timedelta(days=i)
        for i, d in enumerate(dates))
    check("dates are contiguous daily ISO dates %s..%s" % (dates[0], dates[-1]),
          contiguous and last > first)

    check("published dates are chronologically sorted",
          all(published[i]["date"] <= published[i + 1]["date"]
              for i in range(len(published) - 1)))

    # Field allow-list: exactly the intended keys, nothing else.
    check("every JSON record has exactly the 16 allowed keys",
          all(set(rec) == ALLOWED_KEYS for rec in published))

    # Type checks from the JSON side.
    bad_types = [rec["date"] for rec in published
                 if not isinstance(rec["date"], str)]
    for key in COUNT_KEYS:
        bad_types += [rec["date"] for rec in published
                      if rec[key] is not None and not isinstance(rec[key], int)]
    check("counts are JSON integers, dates are strings", not bad_types,
          "bad: %s" % bad_types[:3])

    # Representative values: first, middle, last rows match the CSV.
    expected = csv_rows_to_records(headers, rows)
    for idx, label in [(0, "first"), (len(rows) // 2, "middle"), (len(rows) - 1, "last")]:
        match = expected[idx] == published[idx]
        check("representative row %s (%s) matches CSV values" % (label, expected[idx]["date"]),
              match,
              "csv=%s json=%s" % (expected[idx], published[idx]) if not match else "")

    # Missing uptime handling: '-' in CSV must be null (not 0) in JSON.
    csv_null = sum(1 for r in rows if (r["Uptime"] or "").strip() in ("-", ""))
    json_null = sum(1 for rec in published if rec["uptime"] is None)
    check("'-' uptime in CSV maps to JSON null, count matches",
          csv_null == json_null and csv_null > 0,
          "csv=%d json=%d" % (csv_null, json_null))

    # Subset consistency must hold through the pipeline.
    ok = all(
        (rec["materials_last_12_months"] or 0) <= rec["materials"]
        and (rec["events_last_12_months"] or 0) <= rec["past_events"]
        and (rec["materials_crediting_orcid"] or 0) <= rec["materials"]
        and (rec["events_with_dead_links"] or 0) <= rec["past_events"]
        and (rec["materials_with_dead_links"] or 0) <= rec["materials"]
        for rec in published)
    check("subset counts stay within their totals in the JSON", ok)
    return expected


def run_extract(args, cwd):
    return subprocess.run([sys.executable, EXTRACT] + args,
                          cwd=cwd, capture_output=True, text=True)


def check_exporter():
    print("== extract.py behaviour (subprocess, sandboxed temp dir) ==")
    with tempfile.TemporaryDirectory() as tmp:
        happy = os.path.join(tmp, "out.json")
        res = run_extract(["data.csv", "-o", happy], ROOT)
        check("happy-path export succeeds", res.returncode == 0, res.stderr)
        data = json.load(open(happy))
        _, rows = read_csv_independently()
        check("temp export has same record count and keys as published set",
              len(data) == len(rows) and all(set(r) == ALLOWED_KEYS for r in data))

        # Extra input column must not be exported.
        with open(os.path.join(tmp, "extra.csv"), "w", newline="") as out:
            reader = csv.reader(open(CSV_PATH, newline=""))
            writer = csv.writer(out)
            header = next(reader)
            writer.writerow(header + ["Secret column"])
            for row in reader:
                writer.writerow(row + ["TOPSECRET"])
        extra_out = os.path.join(tmp, "extra.json")
        res = run_extract([os.path.join(tmp, "extra.csv"), "-o", extra_out], tmp)
        check("export with an extra input column succeeds", res.returncode == 0, res.stderr)
        text = open(extra_out).read()
        extra = json.loads(text)
        check("extra input column is NOT exported",
              "TOPSECRET" not in text and "Secret" not in text
              and all(set(r) == ALLOWED_KEYS for r in extra))

        # Failure cases: each must fail loudly and must not touch the target.
        base = csv.reader(open(CSV_PATH, newline=""))
        orig_header = next(base)
        orig_rows = [list(r) for r in base]
        header_i = {h: i for i, h in enumerate(orig_header)}

        def make(csv_path, mutate):
            header, rows = list(orig_header), [list(r) for r in orig_rows]
            mutate(header, rows)
            with open(csv_path, "w", newline="") as out:
                writer = csv.writer(out)
                writer.writerow(header)
                writer.writerows(rows)

        def expect_reject(label, mutate, needle):
            path = os.path.join(tmp, "bad.csv")
            out = os.path.join(tmp, "victim.json")
            with open(out, "w") as f:
                f.write('["sentinel-published-data"]')
            make(path, mutate)
            res = run_extract([path, "-o", out], tmp)
            unchanged = open(out).read() == '["sentinel-published-data"]'
            check("%s: rejected with useful error and output untouched" % label,
                  res.returncode != 0 and needle in res.stderr.lower()
                  and unchanged,
                  "rc=%d stderr=%s unchanged=%s" % (res.returncode, res.stderr.strip(), unchanged))

        def dup(header, rows):
            rows.append(list(rows[-1]))  # same date again
        def negative(header, rows):
            rows[0][header_i["Past events"]] = "-5"
        def badpct(header, rows):
            rows[0][header_i["Uptime"]] = "150"
        def garbage(header, rows):
            rows[0][header_i["Materials"]] = "abc"
        def missingcol(header, rows):
            header.remove("Nodes")
            for r in rows:
                del r[header_i["Nodes"]]
        def baddate(header, rows):
            rows[0][0] = "2026-13-40"

        expect_reject("duplicate date", dup, "duplicate date")
        expect_reject("negative count", negative, "not a non-negative integer")
        expect_reject("percentage > 100", badpct, "between 0 and 100")
        expect_reject("non-numeric value", garbage, "not a non-negative integer")
        expect_reject("missing required column", missingcol, "missing required column")
        expect_reject("invalid calendar date", baddate, "invalid date")


def compute_range_expectations():
    """Independent re-implementation of the documented range semantics,
    reading the CSV with the stdlib. Feeds the browser check."""
    headers, rows = read_csv_independently()
    recs = csv_rows_to_records(headers, rows)
    latest = recs[-1]["date"]
    ly = int(latest[:4])
    by_date = {r["date"]: r for r in recs}

    def range_snapshot(start, end):
        in_range = [r for r in recs if start <= r["date"] <= end]
        return in_range[-1] if in_range else None

    def mom(key, snap):
        y, m = int(snap["date"][:4]), int(snap["date"][5:7])
        if m == 1:
            prev_last = "%04d-12-31" % (y - 1)
        else:
            prev_last = "%04d-%02d-31" % (y, m - 1)
        base = [r for r in recs if r["date"] <= prev_last][-1] if any(
            r["date"] <= prev_last for r in recs) else None
        cur, b = snap[key], (base or {}).get(key) if base else None
        if cur is None:
            return "No value this month"
        if base is None or b is None or b == 0:
            return "No baseline last month"
        pct = (cur - b) / b * 100
        if pct == 0:
            return "No change vs last month"
        return ("Up " if pct > 0 else "Down ") + "%.1f%%" % abs(pct)

    def block(start, end):
        snap = range_snapshot(start, end)
        out = {"start": start, "end": end, "noData": snap is None}
        if snap:
            out["snapshotDate"] = snap["date"]
            out["values"] = {k: v for k, v in snap.items() if k != "date"}
            out["mom"] = {k: mom(k, snap) for k in ("materials", "past_events")}
        return out

    latest_d = datetime.date.fromisoformat(latest)
    return {
        "dataFirst": recs[0]["date"],
        "dataLast": latest,
        "default": block("%04d-01-01" % ly, latest),
        "all": block(recs[0]["date"], latest),
        "twelveMonths": block((latest_d - datetime.timedelta(days=365)).isoformat(), latest),
        "singleDay": block("2026-05-15", "2026-05-15"),
        "noData": {"start": "2020-01-01", "end": "2020-12-31", "noData": True},
        "reversed": {"start": "2026-12-01", "end": "2026-01-01", "reversed": True},
        "byDate": by_date,
    }


def main():
    check_csv_and_json()
    check_exporter()
    expectations = compute_range_expectations()
    expected_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "expected.json")
    with open(expected_path, "w") as handle:
        json.dump(expectations, handle, indent=1)
    print("== wrote expected values for the browser check ==")
    print("  default range %s..%s -> snapshot %s" % (
        expectations["default"]["start"], expectations["default"]["end"],
        expectations["default"]["snapshotDate"]))
    print("  materials MoM: %s | past events MoM: %s" % (
        expectations["default"]["mom"]["materials"],
        expectations["default"]["mom"]["past_events"]))
    print()
    print("PASS: %d   FAIL: %d" % (len(PASS), len(FAIL)))
    if FAIL:
        print("Failed checks:")
        for f in FAIL:
            print("  -", f)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
