# ELIXIR TeSS Dashboard — prototype

A small static prototype demonstrating the proposed TeSS statistics feed
workflow: **CSV → DuckDB export → publishable JSON → static dashboard**.
All displayed values come from **synthetic, locally generated data**.
Nothing here is an official ELIXIR statistic, and no data leaves this
machine.

## Files

| File | Purpose |
|---|---|
| `generate_data.py` | Generates `data.csv` (fixed seed, repeatable). Stdlib only. |
| `data.csv` | Generated sample input. **Outside** the published directory. |
| `extract.py` | DuckDB transformation: validates the CSV and exports `public/results.json` via `COPY ... (FORMAT JSON, ARRAY true)`. |
| `public/results.json` | Generated dashboard data (one JSON array, one object per daily snapshot). |
| `public/dashboard.html` | Static dashboard (inline CSS/JS, `fetch('results.json')`, relative URLs). |
| `public/elixir-nodes.png` | Supplied background art. |
| `tests/verify.py` | Offline checks: data, exporter behaviour, range/MoM expectations. Stdlib + subprocess. |
| `tests/browser_check.py` | Headless-Firefox checks (geckodriver + raw WebDriver JSON; no selenium). |
| `tests/expected.json` | Independently computed expectations consumed by the browser check. |

## Regenerate the pipeline

```sh
python3 generate_data.py          # writes data.csv (549 daily snapshots, seed 20261203)
python3 extract.py                # validates data.csv, writes public/results.json
python3 extract.py path/to/other.csv -o public/results.json   # any compatible CSV
```

`extract.py` exits non-zero (and leaves any existing published dataset
untouched) when it finds missing required columns, duplicate dates,
invalid dates, negative counts, non-numeric values, or percentages
outside 0–100. `-` or empty metric cells are exported as JSON `null`.
The write is atomic: the export goes to a temp file and is renamed over
the published file only after a fully successful `COPY`.

## Serve the dashboard

```sh
python3 -m http.server 8000 --bind 127.0.0.1 --directory public
# open http://127.0.0.1:8000/dashboard.html
```

Stop the server with `Ctrl+C` (or `kill` its PID). The dashboard works
from any static server, including a GitHub Pages subdirectory: it uses
relative URLs only, no build step, no external requests, no
API key or login. The input CSV is never reachable through the server
because it is not inside `public/`.

## Run the checks

```sh
python3 tests/verify.py           # offline: CSV vs JSON, exporter failures, expectations
python3 tests/browser_check.py    # browser: requires the server on 127.0.0.1:8000,
                                  # geckodriver and Firefox on PATH
```

`tests/verify.py` derives every expectation independently from
`data.csv` with the Python standard library (it does not compare the
output with itself), then re-runs `extract.py` in a sandboxed temp
directory for the failure cases. `tests/browser_check.py` renders the
page in headless Firefox, checks representative cards against those
independently computed values (default range, single-day range,
presets), verifies the reversed-range and no-data states, the
zero-baseline and missing-baseline month-on-month messages, null-uptime
rendering, and asserts no uncaught JS errors. It saves
`tests/screenshot.png` for visual comparison.

## Assumptions (to confirm with the data provider)

- **CSV schema is assumed, not confirmed.** The notes list metric names
  for one date but not a feed layout. We assume a *wide* CSV, one row
  per daily snapshot, with exactly the 16 headers in
  `generate_data.py`. The exporter rejects input that lacks them; a real
  feed with the same headers drops in without changing the dashboard.
- **`-` / empty = null**, rendered as `—` (e.g. unavailable Uptime),
  never as zero.
- **Range semantics** (as specified for the prototype):
  - Headline cards show the **latest snapshot on or before the end
    date, within the selected range** — snapshot counts and rolling
    12-month values are shown as recorded, never summed/averaged.
  - A range with no snapshots shows a no-data state.
  - Charts show the snapshots within the selected range.
  - Month-on-month (Materials, Past events) compares against the
    **latest snapshot in the previous calendar month**, which may lie
    outside the selected range. A missing or zero baseline shows
    “No baseline last month”.
- **Relative presets are anchored to the latest available data date**
  (this is an offline snapshot prototype): “This year to date” =
  Jan 1 of that year → latest date; “Last 12 months” = latest date
  minus 365 days → latest date.
- Default range is **This year to date**. Ranges are inclusive calendar
  dates; a reversed range is rejected with a message.

## Intentional deviations from the mock-ups

- **No map and no “most popular learning paths”** — the available
  fields cannot define them (spec exclusion). The freed space holds
  two historical charts (Materials, Past events) plus a row of the
  remaining feed metrics.
- **Text heading, no invented logo.** The supplied background asset
  (`elixir-nodes.png`) itself contains a heading/logo band; the CSS
  shows only the node-network part of the image (the band is cropped),
  centred-left as in the mock-up, and the page title is plain text.
- **Month-on-month is shown inside the Materials / Past events cards**
  rather than beside them (responsive layout, not fixed coordinates).
- **Uptime card text is dark on orange** for sufficient contrast
  (white-on-orange in the mock fails WCAG for small text).
- The mock’s “View live uptime” link is omitted: the dashboard makes
  no external requests.
- All numbers in the mock-ups/notes are ignored; displayed values are
  always computed from `data.csv`.

## Deviations / open questions to report

- The actual feed layout, cadence and value semantics (especially
  whether “Accesses per month (avg)” is already a monthly average) need
  confirmation before the exporter’s column list is treated as a
  contract.
- Whether month-on-month should compare same-calendar-month or
  snapshot-to-snapshot 30 days apart.
- Whether Uptime should come from a live source in the real product
  (the notes suggest it is often unavailable).

## Dependencies

- Python 3.8+ with `duckdb` (tested with 2.0.1) — for `extract.py`.
  `generate_data.py` and the tests use only the standard library.
- Firefox + `geckodriver` (or any local browser) — only for
  `tests/browser_check.py`; the dashboard itself needs no browser tooling.
