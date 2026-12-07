Prompt 1 — send first, wait for the report:

Before doing anything else, orient and report (do not create or modify
project files; read-only exploratory commands and temporary scripts are
permitted):
1. Describe data.csv exactly: header, row count, first/last date, and which
   characteristics show it is synthetic.
2. List every table in the dump from tess_redacted-schema.sql with its column
   count, and count the rows in each COPY block of tess_redacted.sql.
   In PostgreSQL text COPY format every row is exactly one physical line
   (newlines inside fields appear as the two characters \n), so the row
   count of a block is the number of lines between its COPY header and the
   "\." terminator.
3. State the earliest and latest timestamp you can find anywhere in the dump,
   and which table/column they came from.

Prompt 2 — send after the orientation report:


# Derive the real TeSS statistics feed from the database dump

## Before you begin
Restate the Hard rules below verbatim, confirm which files you may and may
not modify, and state the first action you will take. Then stop and wait for
my go-ahead. You can also ask questions to query me about any ambiguity or
problems you can see.

The objective is not to produce a complete-looking dataset, but to produce
the most complete dataset that can be justified by the available evidence,
using the simplest defensible method.

## Goal
Produce a real daily-snapshot feed CSV that is a drop-in for the synthetic
data.csv: exactly its 16 columns in that order, one row per calendar day,
every value computed from the PostgreSQL dump in this directory.

## Inputs (all in this directory)
- tess_redacted.sql — PostgreSQL text dump (~3.24M lines). Data lives in COPY
  blocks: `COPY public.<table> (...) FROM stdin;` ... rows ... `\.`.
  Text-format escaping: NULL is the token `\N`; embedded tab/newline/backslash
  appear as `\t`, `\n`, `\\`.
- tess_redacted-schema.sql — DDL-only extract of the same dump (3,896 lines).
  READ-ONLY reference; make no changes to it or to tess_redacted.sql.
- WORK3.md — the project spec. Section 1 fixes the 16 column names and
  describes how the feed is consumed. It is authoritative for the header.
- notes — metric NAMES only. The numbers in it are WRONG JUNK DATA. Never use
  them for calibration, validation, targets or "plausibility" checks.
- data.csv — synthetic example. Right shape; every value and the row count
  are wrong. Do not reuse its date range (2025-06-03..2026-12-03) or any
  value.
- extract.py, public/ — existing downstream consumer (CSV → results.json →
  dashboard). Treat the implementation as read-only. Regeneration of
  public/results.json using extract.py is permitted during verification. Do
  not modify extract.py, the dashboard, or its supporting assets.
  If the existing downstream consumer cannot correctly process the derived
  feed, report the incompatibility and propose changes. Do not implement
  those changes without confirmation.
- Files ending in `~` are editor backups; ignore.

## Hard rules
1. Success means defensible definitions verified against the dump — NOT
   matching any reference numbers, including notes or data.csv.
2. Prefer the simplest defensible definition. If full historical
   reconstruction of a metric would require extensive mining of the audit
   log, first check whether a simpler stated assumption is adequate, and
   present the trade-off (simpler assumption vs reconstructed history) at
   the checkpoint rather than silently choosing either.
3. `Uptime` is not derivable from the dump: emit `-` (null) on every row.
4. Establish the temporal coverage of the source data.
   - Identify the earliest and latest relevant observations, distinguishing
     observation timestamps, record creation and modification timestamps,
     and scheduled future dates (e.g. event start dates).
   - Establish the dump's likely extraction date from available evidence. If
     it cannot be determined reliably, report this and propose a defensible
     alternative.
   - Propose the feed's date range based on the coverage of the recoverable
     metrics. Different metrics may have different historical coverage.
   - Produce one row per calendar day, using an explicitly stated time zone
     and end-of-day convention.
   - Historical values must reflect information that was true at the
     relevant date. Filtering records by creation date alone is not
     sufficient if their subsequent state has changed.
   - Distinguish between zero, unknown, and not applicable.
5. No external services, no network calls, no publishing anywhere.
6. The dump contains personal and potentially sensitive data (emails,
   password hashes, ORCIDs, IP addresses).
   - Never commit the dump, per-table extracts, intermediate datasets, or
     anything containing personal or sensitive data to Git.
   - Do not reproduce personal or sensitive values in terminal output,
     diagnostic messages, logs, reports, or verification evidence.
   - Where diagnostic examples are necessary, use redacted or synthetic
     values whilst preserving the relevant structural characteristics.
   - During exploration prefer aggregates (counts, min/max, distinct values
     of non-PII columns) over row samples. When a row must be shown, redact
     PII columns (email, IP, user-agent, ORCID, name, slug).
   - Keep intermediate datasets outside public/.
   - The final feed must contain only the agreed aggregate statistics.
   - Report any potential disclosure risks before making derived datasets
     available beyond the local working environment.
7. If two sources disagree, or a definition has multiple defensible
   readings, STOP and ask me. Do not pick silently, and do not resolve
   ambiguity by choosing the reading that produces nicer numbers.

## Checkpoint — report and WAIT for my confirmation before writing SQL
a. The dump's as-of moment, with the table/column that produced it.
b. The proposed feed date range with the evidence for each bound.
c. For EACH of the 16 columns: your proposed definition in one plain-English
   sentence + the exact tables/columns + a SQL sketch. Where multiple
   defensible definitions exist, list the candidates and your recommendation
   with a one-line reason for each.
d. Data anomalies that will shape the series: bulk-import days (one
   created_at dominating a table), tables with a single timestamp, empty
   tables, and which of activities / ahoy_events / ahoy_visits /
   widget_logs you intend to use for which metric (or why none).
e. Your list of open questions for me.
f. For each metric: the date range over which its values will be null
   (unknown), zero, or a number — so the feed's sparseness can be confirmed
   as acceptable before implementation.

For each proposed metric, classify its historical recoverability:
- Exactly recoverable from the available data.
- Recoverable subject to stated assumptions.
- Partially recoverable, including any limitations on date coverage.
- Not recoverable from the available data.
Explain the evidence for this classification.

Distinguish between knowing the current state of a record and knowing its
state at a particular historical date. Where a historical value cannot be
established, propose using null rather than zero, interpolation or an
invented value.

## Implementation (after I confirm the checkpoint)
- Keep all new work in a subdirectory (e.g. tess_work/).
- Extract the needed tables, load into DuckDB, compute the confirmed
  definitions, write the feed to `data_derived.csv` (exact same 16 headers
  as data.csv). Leave data.csv untouched.
- Then run `python3 extract.py data_derived.csv` and confirm
  public/results.json is consistent with the feed.
- Leave a short README in the work directory: pipeline steps + the final
  confirmed definitions.

## Verification (required; must be independent, not output-vs-itself)
Verification must establish the correctness of the derived values against
the confirmed definitions, independently of the implementation used to
generate them. For historical dates, the independent check must use a
different data path, not just different syntax: e.g. Python
standard-library scans of the raw extracted CSVs, or line-level scans of
the dump itself — never a second query against the same DuckDB database.
(Reconciling the final day against direct queries of the imported database
is a separate, complementary check, since that day reflects current state.)

- Independently verify every recoverable metric at representative dates.
- Include the first, middle and last dates where applicable, as well as
  relevant boundary conditions.
- Check dates surrounding bulk imports, deletions, significant changes and
  rolling-window boundaries.
- Derive invariants from the confirmed metric definitions. Do not assume
  that counts must always increase: counts of existing resources may
  decrease when resources are deleted.
- Verify that missing observations are distinguished from zero.
- Verify that every input row used in the calculations has been interpreted
  correctly, including PostgreSQL COPY escaping, null values and timestamp
  representations.
- Reconcile the final day's metrics against direct queries of the imported
  database wherever possible.
- Verify the output header, row count, date coverage, data types and
  compatibility with the existing downstream consumer.
- Report discrepancies and unresolved questions. Do not silently adjust
  values to satisfy expected invariants.

For each verification check, report what was checked, how the expected
result was established, and whether it passed.

## Authority and interpretation
Different inputs are authoritative for different purposes:
- data.csv: output structure and column ordering only.
- WORK3.md: downstream interface and presentation requirements.
- notes: requested metric names only.
- tess_redacted-schema.sql: declared database structure.
- tess_redacted.sql: available source observations.
- Existing TeSS metric definitions or implementation code, if supplied:
  intended metric semantics.

Do not assume that any one source is authoritative for purposes outside its
stated role.

Where an authoritative metric definition exists, establish whether the
supplied data is sufficient to reproduce it historically.

Where no authoritative definition exists, propose candidate definitions for
human confirmation.

## Deliverables
In addition to data_derived.csv and the reproducible pipeline, produce a
metric definitions document containing, for each metric:
- Name and output column.
- Confirmed semantic definition.
- Source tables and columns.
- Calculation method.
- Historical recoverability and date coverage.
- Assumptions and known limitations.
- Missing-value semantics.
- Verification method and results.

Record the agreed decisions from the checkpoint, including rejected
alternative definitions and the reasons for rejecting them.

The pipeline must be repeatable against a subsequent compatible database
dump without requiring an AI agent.

