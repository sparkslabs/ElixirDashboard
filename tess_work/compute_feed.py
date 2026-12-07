#!/usr/bin/env python3
"""Step 2: compute the daily-snapshot statistics feed with DuckDB.

Reads tess_work/extracted/*.tsv (produced by extract_tables.py), computes
the 16 confirmed feed columns for every calendar day in the configured
range, and writes data_derived.csv to the project root with exactly the
16 headers of data.csv (see WORK3.md section 1).

Confirmed definitions (2026-12-07; provisional pending domain review):
  * All timestamps in the dump are treated as UTC.
  * Day convention: the row for date D reflects records with
    created_at::date <= D (true at 23:59:59.999999 UTC on D).
  * "Trailing 12 calendar months" window for day D:
    [first day of (D's month - 11), D] inclusive.
  * Event reference date: start::date if valid (year 2000..2100), else
    end::date if valid, else the event is excluded from the three event
    date metrics (exclusions documented in METRIC_DEFINITIONS.md).
  * Accesses per month (avg): widget_logs rows (server-side requests to
    the events#redirect endpoint) with created date inside the trailing
    12-calendar-month window, divided by 12, rounded half-up. Null while
    the window extends before the first observed widget_log date.
  * % scraped content: 100 * (scraper_record=t events created <= D
    + scraper_record=t materials created <= D) / (events created <= D
    + materials created <= D), rounded half-up to 1 decimal place; null
    when the denominator is 0. Assumes scraper_record is immutable after
    creation (the dump cannot prove this historically).
  * Dead links and ORCID metrics: current-state counts on the final day
    only; null on all earlier days (no history exists in the dump).
  * Uptime: '-' on every row (not derivable from the dump).

Usage:  python3 compute_feed.py [output-csv-path]
        (default: ../data_derived.csv relative to this script)
"""

import csv
import os
import sys

import duckdb

# ----------------------------- configuration ------------------------------
HERE = os.path.dirname(os.path.abspath(__file__))
EXTRACTED = os.path.join(HERE, "extracted")

START_DATE = "2016-03-04"      # earliest genuine record timestamp in dump
END_DATE = "2026-12-03"        # dump as-of moment (latest observation)
VALID_YEAR_MIN = 2000           # event start/end years considered valid
VALID_YEAR_MAX = 2100
# HTTP codes treated as potentially transient, hence NOT counted as dead
# links: 403 bot-blocking, 429 rate limiting, 49x vendor/non-standard,
# 5xx server-side errors. Definitive client errors (400, 401, 404, 409,
# 410 and rare non-standard 4xx) ARE counted.
TRANSIENT_CODES = (403, 429, 491, 492, 493, 500, 502, 503, 526, 530)

HEADERS = [
    "date",
    "Accesses per month (avg)",
    "Upcoming events",
    "Events in last 12 months",
    "Past events",
    "Materials in last 12 months",
    "Materials",
    "Learning Paths",
    "Content providers",
    "Nodes",
    "% scraped content",
    "Users with linked ORCID",
    "Materials crediting someone with an ORCID",
    "Uptime",
    "Events with dead links",
    "Materials with dead links",
]
# --------------------------- end configuration ---------------------------

NULL = "-"  # CSV null representation; extract.py maps '-' and '' to null


def fmt_int(v):
    return NULL if v is None else str(int(v))


def fmt_pct1(v):
    return NULL if v is None else "%.1f" % v


def main(argv):
    out_path = argv[1] if len(argv) > 1 else os.path.join(
        HERE, os.pardir, "data_derived.csv")

    con = duckdb.connect()

    # 1. Load extracts as raw all-varchar tables.
    for name in ("events", "materials", "widget_logs", "learning_paths",
                 "content_providers", "nodes", "profiles", "people",
                 "link_monitors"):
        path = os.path.join(EXTRACTED, name + ".tsv")
        if not os.path.exists(path):
            sys.exit("error: missing extract %s (run extract_tables.py first)"
                     % path)
        con.execute(
            "CREATE TABLE {n}_raw AS SELECT * FROM read_csv(?, header=true,"
            " all_varchar=true, delim='\t', quote='')".format(n=name), [path])

    # 2. Typed views; PostgreSQL text-format NULL '\N' -> SQL NULL.
    con.execute("""
    CREATE VIEW events_v AS
    SELECT
      CAST(created_at AS DATE) AS cdate,
      (scraper_record = 't') AS scraped,
      CASE
        WHEN start IS NOT NULL
             AND CAST(substr(start, 1, 4) AS INTEGER)
                 BETWEEN {vmin} AND {vmax}
          THEN CAST(start AS DATE)
        WHEN end_ IS NOT NULL
             AND CAST(substr(end_, 1, 4) AS INTEGER)
                 BETWEEN {vmin} AND {vmax}
          THEN CAST(end_ AS DATE)
        ELSE NULL
      END AS ref
    FROM (SELECT NULLIF(start, '\\N') AS start,
                 NULLIF("end", '\\N') AS end_,
                 NULLIF(created_at, '\\N') AS created_at,
                 NULLIF(scraper_record, '\\N') AS scraper_record
          FROM events_raw)
    """.format(vmin=VALID_YEAR_MIN, vmax=VALID_YEAR_MAX))

    con.execute("""
    CREATE VIEW materials_v AS
    SELECT CAST(created_at AS DATE) AS cdate,
           (scraper_record = 't') AS scraped
    FROM (SELECT NULLIF(created_at, '\\N') AS created_at,
                 NULLIF(scraper_record, '\\N') AS scraper_record
          FROM materials_raw)
    """)

    con.execute("""
    CREATE VIEW widget_v AS
    SELECT CAST(created_at AS DATE) AS cdate
    FROM (SELECT NULLIF(created_at, '\\N') AS created_at
          FROM widget_logs_raw)
    """)

    for name in ("learning_paths", "content_providers", "nodes"):
        con.execute("""
        CREATE VIEW {n}_v AS
        SELECT CAST(created_at AS DATE) AS cdate
        FROM (SELECT NULLIF(created_at, '\\N') AS created_at
              FROM {r}_raw)
        """.format(n=name, r=name))

    con.execute("""
    CREATE VIEW profiles_v AS
    SELECT CAST(NULLIF(user_id, '\\N') AS BIGINT) AS user_id,
           CAST(NULLIF(orcid_flag, '\\N') AS INTEGER) AS orcid_flag
    FROM profiles_raw
    """)

    con.execute("""
    CREATE VIEW people_v AS
    SELECT CAST(NULLIF(orcid_flag, '\\N') AS INTEGER) AS orcid_flag,
           NULLIF(resource_type, '\\N') AS resource_type,
           CAST(NULLIF(resource_id, '\\N') AS BIGINT) AS resource_id
    FROM people_raw
    """)

    con.execute("""
    CREATE VIEW link_v AS
    SELECT CAST(NULLIF(lcheck_id, '\\N') AS BIGINT) AS lcheck_id,
           NULLIF(lcheck_type, '\\N') AS lcheck_type,
           CAST(NULLIF(code, '\\N') AS INTEGER) AS code
    FROM link_monitors_raw
    """)

    # 3. Date dimension + trailing-12-calendar-month window start.
    con.execute("""
    CREATE TEMP TABLE dims AS
    SELECT unnest(generate_series(DATE '{s}', DATE '{e}',
                                 INTERVAL 1 DAY))::DATE AS d
    """.format(s=START_DATE, e=END_DATE))
    con.execute("""
    CREATE TEMP TABLE win AS
    SELECT d, CAST(date_trunc('month', d) - INTERVAL 11 MONTHS AS DATE)
           AS wstart
    FROM dims
    """)

    def per_day(sql):
        """Run a query returning (date, value) and dict-ify it."""
        return dict(con.execute(sql).fetchall())

    def per_day_multi(sql):
        """Run a query returning (date, v1, v2, ...); map date -> tuple."""
        return {r[0]: r[1:] for r in con.execute(sql).fetchall()}

    # 4. Per-day components. Each cumulative/rolling metric is computed in
    #    its own query so no cross-product can multiply rows.
    ev = per_day_multi("""
    SELECT w.d,
      count(*) FILTER (WHERE e.ref IS NOT NULL AND e.ref <= w.d) AS past,
      count(*) FILTER (WHERE e.ref IS NOT NULL AND e.ref > w.d)
        AS upcoming,
      count(*) FILTER (WHERE e.ref IS NOT NULL
                        AND e.ref >= w.wstart AND e.ref <= w.d) AS in12m,
      count(*) FILTER (WHERE e.scraped) AS scraped,
      count(*) AS created
    FROM win w JOIN events_v e ON e.cdate <= w.d
    GROUP BY w.d
    """)
    # ev maps d -> (past, upcoming, in12m, scraped, created).
    def col(idx):
        return {d: r[idx] for d, r in ev.items()}
    past, upcoming, ev12 = col(0), col(1), col(2)
    ev_scraped, ev_created = col(3), col(4)

    mat = per_day_multi("""
    SELECT w.d,
      count(*) FILTER (WHERE m.cdate >= w.wstart AND m.cdate <= w.d)
        AS in12m,
      count(*) FILTER (WHERE m.scraped) AS scraped,
      count(*) AS created
    FROM win w JOIN materials_v m ON m.cdate <= w.d
    GROUP BY w.d
    """)
    mat12 = {d: r[0] for d, r in mat.items()}
    mat_scraped = {d: r[1] for d, r in mat.items()}
    mat_created = {d: r[2] for d, r in mat.items()}

    lp = per_day("""
    SELECT w.d, count(*) FROM win w JOIN learning_paths_v x
      ON x.cdate <= w.d GROUP BY w.d
    """)
    cp = per_day("""
    SELECT w.d, count(*) FROM win w JOIN content_providers_v x
      ON x.cdate <= w.d GROUP BY w.d
    """)
    nd = per_day("""
    SELECT w.d, count(*) FROM win w JOIN nodes_v x
      ON x.cdate <= w.d GROUP BY w.d
    """)

    first_widget = con.execute(
        "SELECT min(cdate) FROM widget_v").fetchone()[0]
    widget_daily = per_day(
        "SELECT cdate, count(*) FROM widget_v GROUP BY cdate")
    wstart_by_day = dict(con.execute(
        "SELECT d, wstart FROM win").fetchall())

    # 5. Final-day state metrics (current state at the dump moment).
    users_orcid = con.execute(
        "SELECT count(DISTINCT user_id) FROM profiles_v "
        "WHERE orcid_flag = 1").fetchone()[0]
    materials_orcid = con.execute("""
        SELECT count(DISTINCT p.resource_id) FROM people_v p
        WHERE p.orcid_flag = 1 AND p.resource_type = 'Material'
          AND p.resource_id IN (SELECT CAST(NULLIF(id, '\\N') AS BIGINT)
                                FROM materials_raw)
        """).fetchone()[0]
    transient_sql = ",".join(str(c) for c in TRANSIENT_CODES)
    events_dead = con.execute("""
        SELECT count(DISTINCT lcheck_id) FROM link_v
        WHERE lcheck_type = 'Event' AND code >= 400
          AND code NOT IN ({t})""".format(t=transient_sql)).fetchone()[0]
    materials_dead = con.execute("""
        SELECT count(DISTINCT lcheck_id) FROM link_v
        WHERE lcheck_type = 'Material' AND code >= 400
          AND code NOT IN ({t})""".format(t=transient_sql)).fetchone()[0]

    # 6. Assemble the feed rows.
    all_days = [d for d, in con.execute(
        "SELECT d FROM dims ORDER BY d").fetchall()]
    end_date = max(all_days)

    rows = []
    for d in all_days:
        denom = ev_created.get(d, 0) + mat_created.get(d, 0)
        pct = None
        if denom > 0:
            pct = int((ev_scraped.get(d, 0) + mat_scraped.get(d, 0))
                      * 100.0 / denom * 10 + 0.5) / 10.0
        accesses = None
        ws = wstart_by_day.get(d)
        if first_widget is not None and ws is not None \
                and ws >= first_widget:
            # trailing 12 calendar months ending with D's month
            n = sum(c for wd, c in widget_daily.items()
                    if ws <= wd <= d)
            accesses = int(n / 12.0 + 0.5)  # round half-up
        is_end = (d == end_date)
        rows.append([
            str(d),
            fmt_int(accesses),
            fmt_int(upcoming.get(d, 0)),
            fmt_int(ev12.get(d, 0)),
            fmt_int(past.get(d, 0)),
            fmt_int(mat12.get(d, 0)),
            fmt_int(mat_created.get(d, 0)),
            fmt_int(lp.get(d, 0)),
            fmt_int(cp.get(d, 0)),
            fmt_int(nd.get(d, 0)),
            fmt_pct1(pct),
            fmt_int(users_orcid) if is_end else NULL,
            fmt_int(materials_orcid) if is_end else NULL,
            NULL,  # Uptime: never derivable from the dump
            fmt_int(events_dead) if is_end else NULL,
            fmt_int(materials_dead) if is_end else NULL,
        ])

    with open(out_path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(HEADERS)
        w.writerows(rows)

    first_acc = next((r[0] for r in rows if r[1] != NULL), None)
    print("wrote %s: %d rows (%s .. %s)"
          % (out_path, len(rows), rows[0][0], rows[-1][0]))
    print("final-day: users_orcid=%s materials_orcid=%s events_dead=%s "
          "materials_dead=%s" % (users_orcid, materials_orcid,
                                 events_dead, materials_dead))
    print("first Accesses value on %s (first widget_log date: %s)"
          % (first_acc, first_widget))


if __name__ == "__main__":
    main(sys.argv)