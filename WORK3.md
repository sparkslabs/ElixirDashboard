# WORK3.md — ELIXIR TeSS dashboard prototype


Create a working static dashboard based on the supplied mock-ups, using synthetic CSV data representing the proposed TeSS statistics feed. The aim is to demonstrate the complete workflow, not to reproduce every visual detail or establish the final reporting semantics.

Read this entire file before starting.

Use the following supplied files as reference material:
- ./pictures/Screenshot_20261203_150541.png — primary visual reference for the dashboard, including its layout, metric cards, colours, typography and icons.
- ./pictures/Screenshot_20261203_150654.png — visual reference for the expanded date-range selector and its intended interaction.
- ./elixir-nodes.png — background image to use in the implemented dashboard.
- ./notes — source of the proposed metric names.

Inspect the reference images before implementing the dashboard. Use them to inform the visual design, subject to the functional requirements and scope described below.

Do not use the numbers in the mock-ups or notes as required outputs. All displayed metric values must come from the generated data.

Create the following files (additional local assets or tests are fine):

- `generate_data.py` — generates synthetic input data.
- `data.csv` — generated sample input, outside the published directory.
- `extract.py` — DuckDB transformation from CSV to publishable JSON.
- `public/results.json` — generated dashboard data.
- `public/dashboard.html` — static dashboard.
- `README.md` — how to regenerate, test and serve the dashboard, including assumptions.

Do not download external assets, send data to remote services, publish to GitHub, or use real confidential data. Keep the prototype small. Use Python, DuckDB, HTML, CSS and JavaScript; no running application backend, external CDNs or mandatory JavaScript build system. If a required dependency is missing, report it rather than bypassing these restrictions.

## 1. Generate sample CSV data

The supplied notes describe metrics for a single date but do not establish the actual CSV layout. For this prototype assume a wide CSV with one row per daily snapshot, using the following column names (case and punctuation as shown):

```csv
date,Accesses per month (avg),Upcoming events,Events in last 12 months,Past events,Materials in last 12 months,Materials,Learning Paths,Content providers,Nodes,% scraped content,Users with linked ORCID,Materials crediting someone with an ORCID,Uptime,Events with dead links,Materials with dead links
```

Generate at least 18 months of daily synthetic snapshots ending on 2026-12-03. Use a fixed random seed to make regeneration repeatable. Use ISO dates (YYYY-MM-DD), non-negative counts, and numeric percentages between 0 and 100 (not fractions). Vary the values realistically over time so date selection and month-on-month comparisons can be demonstrated. Cumulative totals should generally grow; rolling counts and upcoming events may fluctuate. Keep rolling counts and subset counts consistent with corresponding totals where applicable. Include some unavailable uptime values, represented by `-`, as in the notes. No names, identifiers, URLs, or individual usage records are needed.

Document that this is an assumed synthetic schema, not a confirmed specification of the actual feed. Keep the generator independent of the exporter so a compatible real CSV can be substituted later without changing the dashboard.

## 2. Create the DuckDB exporter

Use DuckDB from a small Python program. Read the CSV directly, validate the expected columns and data types, and use DuckDB's `COPY (...) TO ... (FORMAT JSON, ARRAY true)` to export one JSON array to `public/results.json`.

- Accept an input CSV path, defaulting to `data.csv`.
- Select only the date and explicitly approved metric columns; never export arbitrary additional input columns.
- Use stable, descriptive JSON keys, documenting their correspondence to the source headers.
- Treat `-` or empty metric values as null, not zero. Reject invalid non-empty values, duplicate dates, negative counts, invalid percentages and missing required columns with useful errors.
- Sort chronologically and preserve snapshot dates and numeric types.
- Validate before replacing an existing published dataset; a failed export must not leave a partially written result.

This is a demonstration of a publication boundary, not a claim that these metrics have been approved for real public disclosure. No input CSV or raw data belongs in `public/`.

## 3. Run the pipeline

Run the generator and exporter. Confirm that `public/results.json` contains the expected number of snapshots and only the intended fields. The dashboard must use the JSON data, not embedded copies of the generated values.

## 4. Create the static dashboard

Use the supplied screenshots as a guide to the overall look: deep blue background, large white heading `ELIXIR TeSS Dashboard`, dark grey metric cards with prominent light numbers, orange accents, and a date-range control towards the top right. Use a responsive layout, not fixed screenshot coordinates.

If an authorised, clean background or logo asset is supplied separately, use it locally. Otherwise use CSS for the background and a text heading; do not use a screenshot of a dashboard as the page background or invent an official logo. The third screenshot is a reference for the background/layout, but contains heading and logo elements itself.

### Main view

Use ./pictures/Screenshot_20261203_150541.png as the primary visual reference. Aim to reproduce the overall visual identity, layout, grouping and presentation of the metric cards, whilst accommodating the functional requirements below.

Retain the deep blue background, large white heading ELIXIR TeSS Dashboard, dark grey metric cards with prominent light numbers, orange accents, and a date-range control towards the top right.

Use ./elixir-nodes.png as the background image. Copy this asset into public/ and reference it using a relative URL in the CSS. Use CSS custom properties for the principal colours, typography and background image to make subsequent visual changes straightforward.

Use a responsive layout rather than fixed screenshot coordinates. Exact pixel-level reproduction is not required. Where an element shown in the reference image is explicitly excluded by this specification, adapt the layout accordingly.

Use an authorised logo asset if supplied separately; otherwise use a text heading. Do not invent an official logo.

Omit the map and the popular learning paths ranking for now. The available fields do not define the geographical or per-learning-path breakdown required. Use the available space for one or more simple historical charts, for example Materials and Past events, or leave it empty. Any charts must use the selected range and label the metric and date axes. Do not make up geographical data or rankings.

### Date-range control

Provide a working date-range dropdown or popover, broadly matching the interaction shown in ./pictures/Screenshot_20261203_150654.png. Two native date inputs and an Apply button are sufficient; do not build a custom calendar widget unless necessary. Display the applied range in the collapsed control. Include useful presets: All available dates, This year to date, Last 12 months and Custom. Anchor relative presets to the latest available data date for this offline snapshot prototype, and document this choice. Default to This year to date. Use inclusive calendar dates and reject reversed ranges with a clear message.

For the prototype, define range semantics as follows (subject to confirmation with the data provider):

- Headline metrics show the latest snapshot on or before the selected end date **within** the selected range. Do not sum or average snapshot counts, rolling twelve-month values or precomputed monthly averages across dates.
- If there is no snapshot in the selected range, display a clear no-data state, not stale metrics or zeros.
- Historical charts, if provided, show snapshots within the selected range.
- Month-on-month comparisons may use a baseline outside the selected range, as defined above.
- Applying a new range updates all affected elements consistently without reloading or contacting a server beyond the initial JSON fetch.

### General behaviour

Use `fetch('results.json')` and handle network errors, malformed data and empty arrays visibly. Use safe DOM methods such as `textContent` for values. Make controls keyboard accessible and preserve sufficient text contrast. The dashboard must work from a static HTTP server, including from a subdirectory on GitHub Pages, without an API key, login, analytics or external requests. Keep all required runtime assets inside `public/` and use relative URLs.

## 5. Verify (required)

Create and execute appropriate checks for the generated data, transformation and dashboard. Verification must derive expected results independently from the input, not simply compare the output with itself. At minimum:

- Independently read the CSV (e.g. Python standard-library `csv`) and confirm snapshot count, date coverage, representative values, missing uptime handling, and the JSON field allowlist. Check that an extra input field is not exported and invalid input is rejected.
- Check that the date range selects the correct snapshot, including a single-day range, a range with no snapshots, and a reversed range. Verify month-on-month changes against independently calculated expected values, including missing/zero baselines.
- Start a local HTTP server in the background, serving only the publication directory:

  ```sh
  python3 -m http.server 8000 --bind 127.0.0.1 --directory public
  ```

- Confirm that `/dashboard.html` and `/results.json` are served correctly and the input CSV is not accessible through the server.
- If a local browser or browser automation tool is available, actually render the page, check representative cards against the independently calculated values, apply a different date range, and check that the displayed values and any charts update. Check that the page has no unexpected browser errors. Capture a screenshot if practical.
- If screenshot capture and image interpretation are available, compare the rendered dashboard against ./pictures/Screenshot_20261203_150541.png. Assess the layout, visual hierarchy, colours, typography, background and relative positioning of the metric cards. Refine the implementation where there are significant unintended visual differences. Do not reintroduce elements deliberately excluded by this specification. Report any remaining visual differences and distinguish intentional design decisions from implementation limitations.
- If browser verification is not possible, perform the available HTTP and logic checks and explicitly report that visual rendering and browser interaction remain unverified. Do not claim to have checked rendering merely by reading the HTML or fetching it over HTTP.

Leave the server running for manual inspection if the environment permits. Report the URL, files created, tests performed and their actual results, any deviations from this specification and outstanding questions. Document how to stop the server and repeat the workflow. Do not claim full completion if required checks have failed or remain unexecuted.
