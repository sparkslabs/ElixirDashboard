# TeSS statistics feed — metric definitions document

Feed: 3,927 rows, one per calendar day, 2016-03-04 .. 2026-12-03
inclusive, 16 columns exactly as specified in WORK3.md §1. Originally
written to `data_derived.csv`; the user replaced `data.csv` with it in
commit e642541, so `data.csv` is now the feed (synthetic version preserved
in git history, commit 909d0ec). All timestamps treated as **UTC**; the
row for day D reflects records with `created_at::date <= D` (end-of-day
convention). Status: **provisional, agreed 2026-12-07, subject to domain
review.** The pipeline is built so each definition can be corrected in one
place and regenerated.

Common conventions:

* **Null** is written `-` in the CSV; `extract.py` maps `-`/empty to JSON
  null. Null means *unknown / not recoverable*, never zero.
* **Zero** is emitted only where absence is established among surviving
  records (e.g. a count of records created by date D is 0 before the first
  such record exists in the dump).
* **Trailing 12 calendar months** window for day D:
  `[first day of (D's month − 11), D]` inclusive.
* **Event reference date**: `start::date` if valid, else `end::date` if
  valid, else the event is excluded from date-based event metrics.
  *Valid* = year within 2000..2100 (config `VALID_YEAR_MIN/MAX`). In the
  current dump: 17,360 events have a valid reference date via start; 1 event
  (start year 1970) recovers via end; 518 events (505 NULL start + 13 junk
  years 0005..0029 with no valid fallback) are excluded and documented.
* **Survivor bias**: the dump contains only rows that survive to the dump
  moment. The audit log (`activities`, 2.85M rows) shows 53,541 distinct
  events created but only 17,878 survive, with just 424 audited destroys —
  ~35k events created in Feb–Mar 2021 were purged at an unknowable date.
  Historical alive-at-D counts are therefore *under*-counts by an unknown
  amount for dates after each unlogged deletion. Per decision #3 this
  prototype accepts survivor-based counts and documents the bias; extensive
  audit-log reconstruction was explicitly not undertaken.

## 1. `date`

* **Definition:** calendar day, UTC, contiguous, end-of-day convention.
* **Source:** feed dimension (generate_series over configured range).
* **Range/coverage:** 2016-03-04 (earliest genuine record timestamp:
  `roles.created_at` 14:06:53) .. 2026-12-03 (dump as-of moment: latest
  observation `ahoy_events."time"` 23:27:16; corroborated by same-day
  maxima in users/widget_logs/materials).
* **Recoverability:** exact. 3,927 rows, no gaps, no duplicates (verified).
* **Missing semantics:** none — every day in range has a row.

## 2. `Accesses per month (avg)`  — PROVISIONAL pending domain review

* **Definition:** number of `widget_logs` requests in the trailing 12
  calendar months ending with D's month, divided by 12, rounded half-up to
  an integer. A "widget_logs request" is one server-side hit of the TeSS
  `events#redirect` endpoint (params prove `controller=events,
  action=redirect`; every row has `resource_type='Event'`, `action`
  uniform; `data` holds the referrer URL; `referrer` column is 91% NULL).
* **Source:** `widget_logs.created_at` (195,914 rows, 2022-04-14 ..
  2026-12-03).
* **Coverage rule:** null while the 12-month window extends before the
  first observed widget date (2022-04-14) → first valued day 2023-04-01
  (window 2022-05-01..2023-04-01 fully observed). Incomplete coverage is
  never silently averaged.
* **Recoverability:** recoverable subject to stated assumptions; exact for
  the window arithmetic.
* **Assumptions/limitations:** (1) counts only this one endpoint — it is a
  lower bound on total service accesses, not a site-wide measure; (2)
  includes automated traffic (the `widget_name` column demonstrably contains
  SQLi/XSS probe strings, i.e. scanners hit this endpoint); (3) no history
  before 2022-04-14.
* **Rejected alternatives:** `ahoy_events` (client-side JS analytics, all
  `Visited Link`, coverage only from 2023-08-19, 28,665 rows) — different
  instrumentation layer; its integer `trackable_id`s reference real event
  ids (2,338/2,481 overlap with surviving events) but widget_logs keys by
  slug, so there is **no reliable join key** and the sources **must not be
  summed** (per instruction). Dividing by covered-months instead of 12 —
  rejected in favour of the simpler strict coverage rule.
* **Missing semantics:** `-` before 2023-04-01 (2,584 rows).
* **Verification:** D8 (raw dump scan of the 2023-04-01 window), B full
  recompute at 18 dates incl. both sides of the coverage boundary.

## 3. `Upcoming events`

* **Definition:** events with `created_at::date <= D` AND valid reference
  date `> D` (an event is past once it has started, so "upcoming" at
  end-of-day D means reference date strictly after D).
* **Source:** `events.start`, `events.end` (validity fallback),
  `events.created_at`.
* **Recoverability:** recoverable subject to assumptions — survivor bias
  applies (events deleted before the dump moment are invisible at every D).
* **Limitations:** excludes the 518 invalid-reference events; junk/junk-era
  start dates excluded by the validity rule; final day may be incomplete
  (dump taken during/after 2026-12-03).
* **Missing semantics:** never null; 0 where no such events exist.
* **Verification:** B recompute (18 dates), C5 final-day reconciliation
  (Past+Upcoming == 17,360 == valid-reference events), D3 raw scan.

## 4. `Events in last 12 months`

* **Definition:** events with `created_at::date <= D` AND reference date
  inside the trailing-12-calendar-month window `[wstart(D), D]`.
* **Source:** as metric 3.
* **Recoverability:** as metric 3 (survivor bias). Note the 2021 purge is
  invisible here: purged events contribute to no D.
* **Verification:** B recompute incl. month-boundary dates 2017-02-28 /
  2017-03-01.

## 5. `Past events`

* **Definition:** events with `created_at::date <= D` AND reference date
  `<= D` ("an event becomes a past event once it has started").
* **Source/ recoverability/ limitations:** as metric 3.
* **Rejected alternative:** audit-log reconstruction of alive-at-D —
  rejected per decision #3 (deletes are ~99% unaudited; reconstruction
  would be extensively mined history with false precision).
* **Verification:** B, C5, D2 (raw scan final-day == 17,105).

## 6. `Materials in last 12 months`

* **Definition:** materials with `created_at::date` inside
  `[wstart(D), D]`. Materials have no scheduled date, so creation date is
  the only date-based reading.
* **Source:** `materials.created_at`. **Recoverability:** survivor-based
  count; 126 audited `material.destroy` (+ possible unaudited deletes) mean
  mild under-count historically.
* **Verification:** B recompute incl. 2026-07-21 (6,674-material bulk
  import day) and window boundaries.

## 7. `Materials`

* **Definition:** cumulative count of materials with
  `created_at::date <= D` (survivor-based).
* **Verification:** B (all 18 dates), C6 (final day == 11,974 == row count),
  C1 (non-decreasing over the series).

## 8. `Learning Paths`

* **Definition:** cumulative count of `learning_paths` with
  `created_at::date <= D`.
* **Coverage:** 0 before 2024-11-27 (first LP created); 15 from 2026-08-05.
  Zero-before-first-row is established absence *among survivors* only.
* **Verification:** B (2024-11-27 checked), C1.

## 9. `Content providers`

* **Definition:** cumulative count of `content_providers` with
  `created_at::date <= D`.
* **Limitation:** audit log shows 830 CP creates vs 212 survivors → heavy
  deletion history; survivor bias documented as for events.
* **Verification:** B, C1.

## 10. `Nodes`

* **Definition:** cumulative count of `nodes` with `created_at::date <= D`
  (23 rows; first 2016-05-26). Per decision: registered nodes counted,
  historical limitation documented (same survivor-bias class).
* **Verification:** B, C1.

## 11. `% scraped content`

* **Definition:** 100 × (scraper_record=t events created ≤ D +
  scraper_record=t materials created ≤ D) ÷ (events created ≤ D +
  materials created ≤ D), rounded half-up to 1 decimal place; `-` when the
  denominator is 0 (only 2016-03-04).
* **Source:** `events.scraper_record`, `materials.scraper_record`,
  `*_created_at`. Current dump final day: (16,087+10,868)/(17,878+11,974)
  = 90.3%.
* **Assumption (documented, immutable-required):** `scraper_record` is set
  at creation and never flipped; the dump cannot prove this historically.
* **Rejected alternative:** averaging the two percentages — rejected per
  decision #4 (weight by record counts).
* **Verification:** B recompute (all 18 dates), A7 range/type checks.

## 12. `Users with linked ORCID`

* **Definition:** final day only: distinct `users` having a profile with a
  non-null `profiles.orcid` → **402**. All earlier days: `-`.
* **Why not historical:** ORCID linkage is not audited anywhere in the dump
  (0 `user.update` parameters mention orcid); backfill-style history would
  be invented. Per decision #6: null except a defensible current value on
  the final day.
* **Verification:** D6 (raw dump scan == 402), C3 null pattern.

## 13. `Materials crediting someone with an ORCID`

* **Definition:** final day only: distinct `materials.id` having ≥1
  `people` row with `resource_type='Material'` and non-null `people.orcid`
  → **1,307**. All earlier days: `-`.
* **Limitation:** the entire `people` table was created 2026-04-03 ..
  2026-12-03 in three bulk loads (10,438 / 4,269 / 12,641 rows) — a
  backfill. Per decision #6 backfill dates must not be mistaken for
  historical attribution dates, so no historical values are emitted. All
  1,307 resource ids map onto surviving materials (verified); 3,544
  materials are credited by any person (9,842 people rows carry ORCIDs).
* **Verification:** D7 (raw scan == 1,307), C3.

## 14. `Uptime`

* **Definition:** not derivable from the dump — `-` on every row (Hard
  rule 3). `extract.py` maps to JSON null (3,927 nulls, verified).

## 15. `Events with dead links`  /  16. `Materials with dead links`

* **Definition:** final day only. Distinct monitored resources (`link_monitors.lcheck_id`)
  whose current `code >= 400` and code **not** in the transient set
  {403, 429, 491, 492, 493, 500, 502, 503, 526, 530} →
  **Events 4,221 / Materials 392**. All earlier days: `-`.
* **Transient rule (decision #5):** 429 (rate limiting), 403 (bot
  blocking), non-standard 49x and 5xx are treated as potentially transient
  and excluded from "dead"; definitive client errors (400, 401, 404, 409,
  410, plus rare 456/490) are counted. The rule is a config tuple
  (`TRANSIENT_CODES`) — one-line change to re-derive.
* **Investigated reliability of "recovered":** each row is a distinct
  (lcheck_id, url) pair = current state per URL; there is no check history.
  `code=200 ⟺ fail_count=0 ⟺ failed_at NULL` holds exactly, and **no row
  exists with code=200 and fail_count>0** — so a recovered link is
  indistinguishable from a never-failed one. "Broken and not subsequently
  recovered" therefore cannot be separated from "broken and recovered"; the
  emitted value counts definitively-failed current states, and recovered
  links (if any were reset to 200) are silently excluded, as the
  decision requires but the schema cannot guarantee.
* **Alternative rule (documented, not used):** count any code ≥ 400 →
  Events 6,813 / Materials 3,256.
* **Verification:** D5 (raw scan matches), C7 (bounds), C3 null pattern.

## Agreed decisions and rejected alternatives (checkpoint 2026-12-07)

| # | Decision | Rejected alternative(s) | Why |
|---|----------|-------------------------|-----|
| 1 | Accesses from `widget_logs`, trailing 12-calendar-month mean, integer, null until window fully observed | `ahoy_events`; summing both; covered-months divisor | widget_logs is the direct request log; sources are different layers with no join key; instruction: do not sum |
| 2 | Event date metrics by reference date (start, fallback end), created ≤ D filter | created_at-only readings for "in last 12 months" | decision #2: past once started; exclude not-yet-added events |
| 3 | Survivor-based historical counts | audit-log alive-at-D reconstruction | decision #3; deletes are ~99% unaudited |
| 4 | % scraped = record-weighted combined | mean of two percentages | decision #4 |
| 5 | Dead links: definitive-failure rule, final day only | any-error≥400 rule; historical series | decision #5; no history exists in schema |
| 6 | ORCID metrics: final day only, null before | backfill-date-as-history | decision #6: backfill ≠ attribution dates |
| 7 | Range 2016-03-04..2026-12-03, UTC, calendar months, zeros only where absence established, Uptime `-`, final day may be incomplete | fixed 365-day windows; earlier trim | decision #7 |

## Verification summary

`verify_feed.py` (Python stdlib only — a different data path from the
DuckDB pipeline) — **28/28 checks pass** (`verification_report.txt`):
structure (header identity with `data.csv`, 3,927 contiguous unique dates,
type/range validation), full independent recomputation of all 16 columns at
18 dates (first day, bulk-import days 2016-03-05 / 2021-02-22..2021-03-12 /
2026-07-21, coverage boundary 2022-04-13/14 and 2023-03-31/04-01, window
boundary 2017-02-28/03-01, backfill start 2026-04-03, final two days),
raw line-level dump scans (block row counts, final-day past/upcoming/
dead-links/ORCID counts, accesses window), series invariants (non-decreasing
cumulative counts, null patterns), and cell-for-cell agreement with
`public/results.json` produced by the unmodified `extract.py`.