#!/usr/bin/env python3
"""Step 3: independent verification of data_derived.csv.

Deliberately avoids DuckDB entirely: every expected value is recomputed
with the Python standard library from tess_work/extracted/*.tsv, and a
set of checks additionally scans the raw PostgreSQL dump line-by-line
(a genuinely different data path). Compares against the generated feed
and, if present, public/results.json (produced by extract.py).

Run:  python3 -I tess_work/verify_feed.py
Exit code 0 = all checks passed.
"""

import csv
import datetime
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
EXTRACTED = os.path.join(HERE, "extracted")
# The feed deliverable. Originally written as data_derived.csv; the user
# replaced data.csv with it in commit e642541 ("Updated data based on data
# dump"). Prefer data_derived.csv if present, else verify data.csv itself.
FEED = os.path.join(ROOT, "data_derived.csv")
if not os.path.exists(FEED):
    FEED = os.path.join(ROOT, "data.csv")
SYNTH = os.path.join(ROOT, "data.csv")
RESULTS = os.path.join(ROOT, "public", "results.json")
DUMP = os.path.join(ROOT, "tess_redacted.sql")

# ---- confirmed definitions (independent restatement; see METRIC_DEFINITIONS.md)
START_DATE = datetime.date(2016, 3, 4)
END_DATE = datetime.date(2026, 12, 3)
VALID_YEAR_MIN, VALID_YEAR_MAX = 2000, 2100
TRANSIENT_CODES = {403, 429, 491, 492, 493, 500, 502, 503, 526, 530}

HEADERS = [
    "date", "Accesses per month (avg)", "Upcoming events",
    "Events in last 12 months", "Past events", "Materials in last 12 months",
    "Materials", "Learning Paths", "Content providers", "Nodes",
    "% scraped content", "Users with linked ORCID",
    "Materials crediting someone with an ORCID", "Uptime",
    "Events with dead links", "Materials with dead links",
]

NULL_TOKEN = "\\N"

checks_run = 0
checks_failed = 0


def check(name, ok, detail=""):
    global checks_run, checks_failed
    checks_run += 1
    status = "PASS" if ok else "FAIL"
    if not ok:
        checks_failed += 1
    line = "[%s] %s" % (status, name)
    if detail:
        line += "  (%s)" % detail
    print(line)
    return ok


def is_null(tok):
    return tok in (NULL_TOKEN, "", "-")


def parse_date(tok):
    if is_null(tok):
        return None
    return datetime.date.fromisoformat(tok[:10])


def month_minus(d, months):
    """First day of the month `months` before d's month."""
    y, m = d.year, d.month - months
    while m <= 0:
        m += 12
        y -= 1
    return datetime.date(y, m, 1)


def round_half_up(x, places=0):
    factor = 10 ** places
    import math
    return int(math.floor(x * factor + 0.5)) / factor if places else \
        int(math.floor(x + 0.5))


# ---------------------------------------------------------------- load feed
def load_feed():
    with open(FEED, newline="", encoding="utf-8") as fh:
        r = csv.reader(fh)
        header = next(r)
        rows = list(r)
    return header, rows


def load_tsv(name):
    path = os.path.join(EXTRACTED, name + ".tsv")
    with open(path, newline="", encoding="utf-8") as fh:
        r = csv.reader(fh, delimiter="\t")
        header = next(r)
        return header, [row for row in r]


def main():
    header, rows = load_feed()

    # ---------------- A. structure ----------------
    check("A1 header matches data.csv exactly",
          header == HEADERS, "header=%r" % (header[:3],))
    with open(SYNTH, newline="", encoding="utf-8") as fh:
        synth_header = next(csv.reader(fh))
    check("A2 header identical to synthetic data.csv header", header == synth_header)
    check("A3 row count == 3927 (2016-03-04..2026-12-03 inclusive)",
          len(rows) == 3927, "rows=%d" % len(rows))
    dates = [r[0] for r in rows]
    check("A4 dates unique", len(set(dates)) == len(dates))
    expected_dates = []
    d = START_DATE
    while d <= END_DATE:
        expected_dates.append(d.isoformat())
        d += datetime.timedelta(days=1)
    check("A5 dates exactly the contiguous daily series start..end",
          dates == expected_dates)
    check("A6 Uptime is '-' on every row", all(r[13] == "-" for r in rows))
    # type checks
    bad = 0
    for r in rows:
        for i in (1, 2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 14, 15):
            v = r[i]
            if v != "-" and not re.match(r"^\d+$", v):
                bad += 1
        v = r[10]
        if v != "-" and not re.match(r"^\d+\.\d$", v):
            bad += 1
        elif v != "-" and not (0.0 <= float(v) <= 100.0):
            bad += 1
    check("A7 all count cells non-negative integers or '-'; pct 0..100 1dp",
          bad == 0, "bad=%d" % bad)

    # ---------------- B. independent recomputation ----------------
    # events
    _, ev_rows = load_tsv("events")
    ev_created = []   # (created_date, ref_date_or_None, scraped)
    invalid_ref = 0
    start_null = 0
    for row in ev_rows:
        start, end, created, scraper = row
        c = parse_date(created)
        s = parse_date(start)
        e = parse_date(end)
        ref = None
        if s is not None and VALID_YEAR_MIN <= s.year <= VALID_YEAR_MAX:
            ref = s
        elif e is not None and VALID_YEAR_MIN <= e.year <= VALID_YEAR_MAX:
            ref = e
        else:
            invalid_ref += 1
        if is_null(start):
            start_null += 1
        ev_created.append((c, ref, scraper == "t"))
    check("B0 events extract row count", len(ev_rows) == 17878,
          "%d" % len(ev_rows))
    check("B0b events start NULL count == 505 (exploration finding)",
          start_null == 505, "%d" % start_null)
    check("B0c invalid-reference events == 518", invalid_ref == 518,
          "%d" % invalid_ref)

    _, mat_rows = load_tsv("materials")
    mat = [(parse_date(r[1]), r[2] == "t") for r in mat_rows]
    _, lp_rows = load_tsv("learning_paths")
    lp = [parse_date(r[0]) for r in lp_rows]
    _, cp_rows = load_tsv("content_providers")
    cp = [parse_date(r[0]) for r in cp_rows]
    _, nd_rows = load_tsv("nodes")
    nd = [parse_date(r[0]) for r in nd_rows]
    _, wd_rows = load_tsv("widget_logs")
    wd_dates = sorted(parse_date(r[0]) for r in wd_rows)
    first_widget = wd_dates[0]

    _, prof_rows = load_tsv("profiles")
    users_orcid = len({r[0] for r in prof_rows
                       if r[1] == "1" and not is_null(r[0])})
    _, ppl_rows = load_tsv("people")
    mat_ids = {r[0] for r in mat_rows}
    materials_orcid = len({r[2] for r in ppl_rows
                          if r[0] == "1" and r[1] == "Material"
                          and r[2] in mat_ids})
    _, lm_rows = load_tsv("link_monitors")
    ev_dead, mat_dead = set(), set()
    for r in lm_rows:
        lid, ltype, code = r
        if is_null(code):
            continue
        c = int(code)
        if c >= 400 and c not in TRANSIENT_CODES:
            if ltype == "Event":
                ev_dead.add(lid)
            elif ltype == "Material":
                mat_dead.add(lid)

    def expected_for(d):
        """Recompute all feed cells for date d, purely in Python."""
        wstart = month_minus(d, 11)
        past = upcoming = ev12 = 0
        ev_scraped = ev_total = 0
        for c, ref, scraped in ev_created:
            if c is None or c > d:
                continue
            ev_total += 1
            if scraped:
                ev_scraped += 1
            if ref is None:
                continue
            if ref <= d:
                past += 1
            else:
                upcoming += 1
            if wstart <= ref <= d:
                ev12 += 1
        mat_total = mat12 = mat_scraped = 0
        for c, scraped in mat:
            if c is None or c > d:
                continue
            mat_total += 1
            if scraped:
                mat_scraped += 1
            if wstart <= c <= d:
                mat12 += 1
        lp_n = sum(1 for x in lp if x is not None and x <= d)
        cp_n = sum(1 for x in cp if x is not None and x <= d)
        nd_n = sum(1 for x in nd if x is not None and x <= d)
        denom = ev_total + mat_total
        pct = None
        if denom > 0:
            pct = round_half_up(
                (ev_scraped + mat_scraped) * 100.0 / denom, 1)
        accesses = None
        if wstart >= first_widget:
            lo = wstart
            # count widget days in [wstart, d]
            import bisect
            n = bisect.bisect_right(wd_dates, d) - \
                bisect.bisect_left(wd_dates, lo)
            accesses = round_half_up(n / 12.0)
        is_end = d == END_DATE
        return [
            d.isoformat(),
            "-" if accesses is None else str(accesses),
            str(upcoming), str(ev12), str(past), str(mat12), str(mat_total),
            str(lp_n), str(cp_n), str(nd_n),
            "-" if pct is None else "%.1f" % pct,
            str(users_orcid) if is_end else "-",
            str(materials_orcid) if is_end else "-",
            "-",
            str(len(ev_dead)) if is_end else "-",
            str(len(mat_dead)) if is_end else "-",
        ]

    feed_by_date = {r[0]: r for r in rows}
    check_dates = [
        "2016-03-04", "2016-03-05", "2017-02-28", "2017-03-01",
        "2021-02-22", "2021-02-28", "2021-03-01", "2021-03-12",
        "2021-06-01", "2022-04-13", "2022-04-14", "2023-03-31",
        "2023-04-01", "2024-11-27", "2026-04-03", "2026-07-21",
        "2026-12-02", "2026-12-03",
    ]
    all_ok = True
    for ds in check_dates:
        exp = expected_for(datetime.date.fromisoformat(ds))
        got = feed_by_date.get(ds)
        if got is None:
            check("B date %s present" % ds, False, "missing row")
            all_ok = False
            continue
        if got != exp:
            diffs = [(HEADERS[i], got[i], exp[i])
                     for i in range(len(exp)) if got[i] != exp[i]]
            check("B full recompute %s" % ds, False, "diffs=%r" % diffs[:6])
            all_ok = False
    check("B all %d check dates match independent recomputation"
          % len(check_dates), all_ok)

    # ---------------- C. invariants over the whole series ----------------
    def series(col):
        return [int(r[col]) if r[col] != "-" else None for r in rows]
    mono_ok = True
    for col in (4, 6, 7, 8, 9):  # Past events, Materials, LP, CP, Nodes
        prev = None
        for v in series(col):
            if prev is not None and v < prev:
                mono_ok = False
                break
            prev = v
    check("C1 Past events / Materials / LP / CP / Nodes non-decreasing",
          mono_ok)
    # null patterns
    acc_null_before = all(r[1] == "-" for r in rows
                          if r[0] < "2023-04-01")
    acc_nonnull_after = all(r[1] != "-" for r in rows if r[0] >= "2023-04-01")
    check("C2 Accesses null before 2023-04-01, valued from 2023-04-01",
          acc_null_before and acc_nonnull_after)
    orcid_cols_null = all(r[11] == "-" and r[12] == "-" and
                          r[14] == "-" and r[15] == "-"
                          for r in rows[:-1])
    orcid_cols_final = rows[-1][11] != "-" and rows[-1][12] != "-" and \
        rows[-1][14] != "-" and rows[-1][15] != "-"
    check("C3 ORCID/dead-link columns null except final day",
          orcid_cols_null and orcid_cols_final,
          "final: %s/%s/%s/%s" % (rows[-1][11], rows[-1][12],
                                   rows[-1][14], rows[-1][15]))
    pct_null = [r[0] for r in rows if r[10] == "-"]
    check("C4 pct null only on 2016-03-04 (zero denominator)",
          pct_null == ["2016-03-04"], "%r" % pct_null[:3])
    # final-day reconciliation vs table totals
    check("C5 final-day Past+Upcoming == events with valid ref (17360)",
          int(rows[-1][4]) + int(rows[-1][2]) == 17878 - invalid_ref)
    check("C6 final-day Materials == materials rows",
          int(rows[-1][6]) == len(mat))
    ev_monitored = len({r[0] for r in lm_rows if r[1] == "Event"})
    mat_monitored = len({r[0] for r in lm_rows if r[1] == "Material"})
    check("C7 final-day dead links <= monitored resources",
          int(rows[-1][14]) <= ev_monitored and
          int(rows[-1][15]) <= mat_monitored,
          "events_dead=%s/%s materials_dead=%s/%s"
          % (rows[-1][14], ev_monitored, rows[-1][15], mat_monitored))

    # ---------------- D. raw dump line-level scans ----------------
    # Genuinely independent path: scan tess_redacted.sql directly for the
    # events, link_monitors, profiles, people, widget_logs and materials
    # COPY blocks and recount key aggregates from raw lines.
    copy_re = re.compile(rb"^COPY public\.([a-z_]+) \((.*)\) FROM stdin;$")
    want_blocks = {"events": [], "link_monitors": [], "profiles": [],
                   "people": [], "widget_logs": [], "materials": []}
    counts = {}
    cur = None
    events_raw_valid_ref_le_final = 0
    events_raw_valid_ref_gt_final = 0
    events_raw_created_1203 = 0
    lm_event_dead, lm_mat_dead = set(), set()
    prof_orcid_users = set()
    ppl_mat_orcid = set()
    mat_ids_raw = set()
    widget_2023_04_01_window = 0
    final = END_DATE
    wstart_apr2023 = month_minus(datetime.date(2023, 4, 1), 11)
    with open(DUMP, "rb") as fh:
        for raw in fh:
            line = raw.rstrip(b"\n")  # last field would keep the newline
            if cur is None and line.startswith(b"COPY public."):
                m = copy_re.match(line)
                if m and m.group(1).decode() in want_blocks:
                    cur = m.group(1).decode()
                    counts[cur] = 0
                continue
            if cur is not None:
                if line == b"\\.":
                    cur = None  # block closed; count retained
                    continue
                counts[cur] = counts.get(cur, 0) + 1
                fields = line.split(b"\t")
                if cur == "events":
                    # header: (id, external_id, title, subtitle, url,
                    # organizer, description, start, "end", ...)
                    start = fields[7].decode(errors="replace")
                    end = fields[8].decode(errors="replace")
                    created = fields[17].decode(errors="replace")
                    def yr(t):
                        m2 = re.match(r"^(\d{4})-", t)
                        return int(m2.group(1)) if m2 else None
                    sy, ey = yr(start), yr(end)
                    ref = None
                    if sy is not None and VALID_YEAR_MIN <= sy <= VALID_YEAR_MAX:
                        ref = datetime.date.fromisoformat(start[:10])
                    elif ey is not None and VALID_YEAR_MIN <= ey <= VALID_YEAR_MAX:
                        ref = datetime.date.fromisoformat(end[:10])
                    if ref is not None:
                        if ref <= final:
                            events_raw_valid_ref_le_final += 1
                        else:
                            events_raw_valid_ref_gt_final += 1
                    if created[:10] == "2026-12-03":
                        events_raw_created_1203 += 1
                elif cur == "link_monitors":
                    # header: (id, url, code, failed_at, last_failed_at,
                    # fail_count, lcheck_id, lcheck_type)
                    code = fields[2].decode(errors="replace")
                    lid = fields[6].decode(errors="replace")
                    ltype = fields[7].decode(errors="replace")
                    if code != NULL_TOKEN:
                        c = int(code)
                        if c >= 400 and c not in TRANSIENT_CODES:
                            if ltype == "Event":
                                lm_event_dead.add(lid)
                            elif ltype == "Material":
                                lm_mat_dead.add(lid)
                elif cur == "profiles":
                    # header includes orcid at position 14 (1-based),
                    # user_id at 9
                    orcid = fields[13].decode(errors="replace")
                    uid = fields[8].decode(errors="replace")
                    if orcid not in (NULL_TOKEN, ""):
                        prof_orcid_users.add(uid)
                elif cur == "people":
                    # header: (id, name, orcid, role, resource_type,
                    # resource_id, profile_id, created_at, updated_at)
                    orcid = fields[2].decode(errors="replace")
                    rtype = fields[4].decode(errors="replace")
                    rid = fields[5].decode(errors="replace")
                    if orcid not in (NULL_TOKEN, "") and rtype == "Material":
                        ppl_mat_orcid.add(rid)
                elif cur == "materials":
                    mat_ids_raw.add(fields[0].decode(errors="replace"))
                elif cur == "widget_logs":
                    # header: (id, widget_name, action, resource_id,
                    # resource_type, data, params, created_at, updated_at,
                    # referrer)
                    created = fields[7].decode(errors="replace")
                    dd = datetime.date.fromisoformat(created[:10])
                    if wstart_apr2023 <= dd <= datetime.date(2023, 4, 1):
                        widget_2023_04_01_window += 1
    check("D1 raw dump block row counts match extracts",
          counts.get("events") == 17878 and
          counts.get("link_monitors") == 21240 and
          counts.get("profiles") == 7990 and
          counts.get("people") == 29703 and
          counts.get("widget_logs") == 195914 and
          counts.get("materials") == 11974,
          "%r" % counts)
    check("D2 raw scan: final-day Past events == 17105",
          events_raw_valid_ref_le_final == int(rows[-1][4]),
          "raw=%d csv=%s" % (events_raw_valid_ref_le_final, rows[-1][4]))
    check("D3 raw scan: final-day Upcoming events == 255",
          events_raw_valid_ref_gt_final == int(rows[-1][2]),
          "raw=%d csv=%s" % (events_raw_valid_ref_gt_final, rows[-1][2]))
    check("D4 raw scan: events created on 2026-12-03 == 817",
          events_raw_created_1203 == 817, "%d" % events_raw_created_1203)
    check("D5 raw scan: final-day dead links match (Event=%d, Material=%d)"
          % (len(lm_event_dead), len(lm_mat_dead)),
          len(lm_event_dead) == int(rows[-1][14]) and
          len(lm_mat_dead) == int(rows[-1][15]))
    check("D6 raw scan: users with ORCID == 402 == feed final day",
          len(prof_orcid_users) == 402 == int(rows[-1][11]),
          "raw=%d" % len(prof_orcid_users))
    check("D7 raw scan: materials crediting ORCID person == 1307",
          len(ppl_mat_orcid & mat_ids_raw) == int(rows[-1][12]),
          "raw=%d" % len(ppl_mat_orcid & mat_ids_raw))
    exp_acc_2023_04_01 = round_half_up(widget_2023_04_01_window / 12.0)
    check("D8 raw scan: Accesses(2023-04-01) == %d" % exp_acc_2023_04_01,
          feed_by_date["2023-04-01"][1] == str(exp_acc_2023_04_01),
          "raw window count=%d" % widget_2023_04_01_window)

    # ---------------- E. results.json compatibility ----------------
    if os.path.exists(RESULTS):
        with open(RESULTS, encoding="utf-8") as fh:
            data = json.load(fh)
        check("E1 results.json object count == feed rows",
              len(data) == len(rows), "%d vs %d" % (len(data), len(rows)))
        keymap = {
            "accesses_per_month_avg": 1, "upcoming_events": 2,
            "events_last_12_months": 3, "past_events": 4,
            "materials_last_12_months": 5, "materials": 6,
            "learning_paths": 7, "content_providers": 8, "nodes": 9,
            "pct_scraped_content": 10, "users_with_linked_orcid": 11,
            "materials_crediting_orcid": 12, "uptime": 13,
            "events_with_dead_links": 14, "materials_with_dead_links": 15,
        }
        mism = 0
        for obj, row in zip(data, rows):
            if obj["date"] != row[0]:
                mism += 1
                continue
            for key, idx in keymap.items():
                v = obj[key]
                cell = row[idx]
                if cell == "-":
                    if v is not None:
                        mism += 1
                elif isinstance(v, float):
                    if abs(v - float(cell)) > 1e-9:
                        mism += 1
                elif v != int(cell):
                    mism += 1
        check("E2 results.json values match data_derived.csv cell-for-cell",
              mism == 0, "mismatches=%d" % mism)
    else:
        print("[SKIP] E results.json not present (run extract.py first)")

    print()
    print("checks run: %d, failed: %d" % (checks_run, checks_failed))
    sys.exit(1 if checks_failed else 0)


if __name__ == "__main__":
    main()