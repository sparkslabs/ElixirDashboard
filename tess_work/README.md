# tess_work — derived TeSS statistics feed pipeline

Produces the real daily-snapshot statistics feed with exactly 16 columns,
one row per calendar day (2016-03-04 .. 2026-12-03, UTC), every value
computed from `../tess_redacted.sql` (genuine redacted dump of the live
TeSS system). The feed was originally written to `../data_derived.csv`;
the user replaced `../data.csv` with it in commit e642541 ("Updated data
based on data dump"), so `data.csv` is now the feed and the synthetic
550-row version is preserved in git history (commit 909d0ec).
`compute_feed.py` still accepts an explicit output path, so either layout
works.

Metric semantics: see `METRIC_DEFINITIONS.md` (the definitions document).
Verification evidence: `verification_report.txt`.

## Pipeline (repeatable, no AI agent required)

```sh
cd tess_work
python3 extract_tables.py     # dump -> extracted/*.tsv  (PII-free projections)
python3 compute_feed.py ../data.csv   # extracted -> feed CSV (DuckDB)
cd .. && python3 extract.py data.csv  # -> public/results.json
python3 -I tess_work/verify_feed.py            # independent verification
```

Steps in order:

1. **`extract_tables.py`** — streams `tess_redacted.sql` once, locates each
   `COPY public.<table>` block by header name (order-independent), and writes
   the columns needed by the feed to `extracted/<table>.tsv`. PostgreSQL
   text-format NULL (`\N`) is preserved verbatim. **No personal data is
   extracted**: the ORCID columns are reduced to 0/1 flags here; emails,
   names, IPs, user agents and slugs are never read out.
2. **`compute_feed.py`** — loads the extracts into DuckDB (in-memory),
   applies the confirmed definitions (all tunables in the configuration
   block at the top of the file) and writes `../data_derived.csv` with the
   exact 16 headers of `data.csv`. Nulls are written as `-`, which
   `extract.py` maps to JSON null.
3. **`extract.py`** (project root, unmodified) — consumes the feed and
   regenerates `public/results.json`. Permitted during verification; the
   file is a tracked deliverable of the dashboard prototype.
4. **`verify_feed.py`** — independent verification (Python standard library
   only, no DuckDB): structure checks, full recomputation of every metric at
   18 boundary/representative dates, raw line-level scans of the dump
   itself, series invariants, and cell-for-cell comparison against
   `public/results.json`. Exit code 0 = all checks passed.

## Re-running against a subsequent dump

* Replace `tess_redacted.sql` (keep the name) and re-run the pipeline.
* Update the configuration block in `compute_feed.py` if needed:
  `START_DATE` / `END_DATE` (set END_DATE to the new dump's as-of moment —
  the latest observation timestamp), `VALID_YEAR_MIN/MAX` (event-date
  validity), `TRANSIENT_CODES` (dead-link rule).
* `extract_tables.py` selects columns by name from the COPY headers, so
  column reordering is tolerated; a removed/renamed column is a hard error.
* `verify_feed.py` hardcodes the current dump's row counts and a few
  expected values as cross-checks — update those constants for a new dump.

## Data handling

* Intermediate extracts live in `tess_work/extracted/` and the DuckDB state
  is in-memory only. Nothing derived from the dump belongs in `public/`
  except `results.json` (approved publication boundary, aggregate-only).
* The dump, the extracts and any future intermediates must never be
  committed to Git. The current `.gitignore` only covers `*~`; consider
  adding the dump and `tess_work/extracted/` before any `git add -A`.
* `data.csv` is untouched and remains the synthetic shape reference.

## Key findings behind the definitions

* The dump is genuine live-system data; as-of moment 2026-12-03 (latest
  observation: `ahoy_events."time"` 2026-12-03 23:27:16).
* ~35k events created in Feb–Mar 2021 (audit log) no longer exist and their
  deletion is unaudited → historical alive-at-D event counts carry an
  unavoidable survivor bias (documented per metric).
* `link_monitors` is current-state-per-URL with no check history: "recovered"
  links are indistinguishable from "never failed" (no row exists with
  code=200 and fail_count>0).
* `widget_logs` (server-side requests to the events#redirect endpoint, from
  2022-04-14) and `ahoy_events` (client-side JS analytics, from 2023-08-19)
  are different instrumentation layers with no reliable join key; per
  instruction they are not summed. The feed uses `widget_logs` only.