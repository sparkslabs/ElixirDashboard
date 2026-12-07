Checkpoint report

a. The dump's as-of moment

2026-12-03, end of day (assume UTC). Evidence:

- The latest observation timestamp anywhere in a real timestamp column is ahoy_events."time" = 2026-12-03 23:27:16. Nothing in any timestamp column falls on 2026-12-04 or later (the 2026-12-04…09 string hits are either future event start dates or YAML blobs inside activities.parameters describing them).
- Corroborating same-day maxima: 817 events rows have created_at on 2026-12-03; max users.created_at 2026-12-03 16:29:43; max widget_logs.created_at 2026-12-03 22:18:45; max materials.updated_at 2026-12-03 16:34:17.
- The file mtimes (2026-12-06) are when the dump was copied to this machine, not when it was taken; the first git commit is 2026-12-03 23:37 UTC — consistent with a dump taken at/after the last observation on 12-03.
- Earliest genuine record timestamp: roles.created_at = 2016-03-04 14:06:53.965967 (users follow at 14:12:00 the same day). This is the app's go-live.

Caveat: "end of day 2026-12-03" vs "early 2026-12-04 before first activity" cannot be distinguished from the data; the difference is at most a few hours and affects only the final row.

b. Proposed feed date range

2016-03-04 through 2026-12-03 inclusive = 3,927 daily rows, UTC, end-of-day convention: a row for day D reflects records with created_at <= D 23:59:59.999999 and scheduled dates (start) compared as dates.

- Start bound: earliest genuine created_at in the dump (roles/users, 2016-03-04). Content itself (events, materials, content_providers) starts 2016-03-05 with an initial migration of 2,874 events.
- End bound: the dump's as-of moment (a).
- Per your instruction the range starts at the earliest genuine record even though most usage-based metrics are null for the first years (see f).

c. Proposed definitions for the 16 columns

1. date — calendar day, UTC, as above. No ambiguity.

2. Accesses per month (avg) — ⚠️ AMBIGUOUS, candidates:
- A. widget_logs (195,914 rows, all action='events#redirect', 2022-04-14 → 2026-12-03): trailing-12-month mean of monthly counts as of D. Longer coverage, higher volume.
- B. ahoy_events (28,665 rows, all name 'Visited Link', 2023-08-19 → 2026-12-03): same construction. This is the app's own analytics (Ahoy), plausibly what "accesses" means.
- C. both summed.
- Note: extract.py validates this column as a non-negative integer (count kind), so whatever we choose must be rounded to an integer in the CSV. Recommendation: your call — B is semantically closest to "accesses"; A has longer history.

3. Upcoming events — candidates: (a) events with start::date >= D, excluding NULL start; (b) same but including the 505 NULL-start events as "upcoming" (they're not past); (c) end >= D instead of start. *Recommendation: (a). NULL-start events are unknown, not upcoming; junk-year starts (0005–0029, 1970: 13 rows) are excluded automatically since they're always < D… except they'd count as "past" in metric 5 — see below.* Sketch: SELECT count(*) FROM events WHERE start IS NOT NULL AND start::date >= :D.

4. Events in last 12 months — candidates: (a) start::date within [D − 12 months, D] (events that took place); (b) created_at within the window (events added). Recommendation: (a) — it's the user-meaningful reading and is immune to the 2021 deletion problem only partially (deleted events vanish either way). Sketch: count(*) WHERE start::date BETWEEN :D - interval '12 months' AND :D.

5. Past events — candidates: (a) events with created_at <= D (cumulative "events ever added, among survivors"); (b) events with start::date < D (events that have taken place); (c) audit-log reconstruction of alive-at-D — not viable: the audit log shows 53,541 distinct created event ids but only 17,878 survive, with just 424 audited destroys (≈35k events created in Feb–Mar 2021 were purged without audit, at an unknown date). Recommendation: (a), with the documented survivor bias. This is the Rule-2 trade-off: any historical "how many events existed on day D" is under-counted by later-deleted events whose deletion dates are unknowable from the dump.

6. Materials in last 12 months — candidates: (a) created_at in window; (b) updated_at/last_scraped in window. Recommendation: (a), consistent with metric 4(b)… actually consistent with 4(a) would be start-date, but materials have no scheduled date, so created_at is the only date-based reading.

7. Materials — count of materials with created_at <= D (survivors only; 126 audited material.destroy, possible unaudited deletions — same bias class as metric 5). Sketch: count(*) WHERE created_at <= :D.

8. Learning Paths — count of learning_paths with created_at <= D (15 rows total; first 2024-11-27 → null or 0 before that date? — see f: I propose emitting 0 only from the first creation date onward, null before; alternatively null for the whole pre-history. Your call, but note 0 is a true statement only if the feature didn't exist before — the table's first row is 2024-11-27 and the audit log's first learning_path.create is 2025-05-28).

9. Content providers — count of content_providers with created_at <= D (212 rows; audit shows 830 CP creates vs 64 destroys → heavy CP deletion history, same survivor-bias caveat).

10. Nodes — count of nodes with created_at <= D (23 rows; trivially exact).

11. % scraped content — candidates: (a) % of events with scraper_record = t among those created ≤ D (currently 16,087/17,878 = 90.0%); (b) same for materials (10,868/11,974 = 90.8%); (c) combined events+materials. Recommendation: (c) combined, if you want one number for "content"; otherwise tell me which. Assumption required: scraper_record is set at creation and never flipped — the dump can't prove that historically. events.source is uniformly 'tess' and carries no information. Precision: I propose 1 decimal place (extract.py accepts floats 0–100).

12. Users with linked ORCID — the ORCID link lives in profiles.orcid (402 distinct users currently; profiles.orcid_authenticated is true for only 34). No history exists: the audit log never records an ORCID linkage (0 user.update parameters mention orcid). Options: (a) null for every day except the final day, which gets 402; (b) null everywhere; (c) 402 on all days (invents history — violates the spec's null-over-invented rule). Recommendation: (a).

13. Materials crediting someone with an ORCID — candidates: (a) materials with ≥1 people row (resource_type='Material') whose orcid is set — currently 1,307 distinct materials — but the entire people table was created 2026-04-03 → 2026-12-03 in three bulk loads (10,438 / 4,269 / 12,641 rows), i.e. a backfill; (b) materials whose creator (materials.user_id → profiles.orcid) has an ORCID — same no-history problem as metric 12; (c) mine the 2,485 material.update_parameter audit rows containing ORCID-pattern values for linkage history — this is the Rule-2 "extensive audit mining" option. Recommendation: (a), null before 2026-04-03, with the caveat that backfill dates ≠ credit dates; values from 2026-04-03 onward are "as known at the dump", not necessarily as known at each historical date.

14. Uptime — - on every row (Rule 3). extract.py maps - → null. ✓

15. Events with dead links — link_monitors holds current state only (no created_at; columns: code, failed_at, last_failed_at, fail_count, lcheck_id, lcheck_type). 12,788 Event rows; 6,813 distinct Event resources have ≥1 error-code row (404/403/429/49x/5xx); 3,058 resources overall have mixed history (recovered/flapped), up to 3 rows per resource. Historical values are not recoverable. Proposal: null for every day except the final day, which gets the current count under a stated rule (candidates: "≥1 error row ever" = 6,813; or "latest check errored" — needs a row-ordering rule using failed_at/last_failed_at). Your call on the rule.

16. Materials with dead links — same structure; 3,256 distinct Material resources with ≥1 error row. Same proposal. (There are also 63 ExternalResource monitors — no feed column for them.)

d. Data anomalies shaping the series

- Bulk-import / purge days: 2016-03-05 (2,874 events — initial migration); Feb–Mar 2021 (35,425 event.create audit rows; ~35k subsequently purged — only 520 surviving events have created_at in 2021, and the purge date is unknowable); 2022-08-12 (560 events, 356 materials); 2024-02-03 (526 materials); 2026-04-03 / 05-30 / 06-09 (people backfills: 10,438 / 4,269 / 12,641); 2026-07-21 (6,674 materials in one day — 56% of all materials); 2026-12-03 (817 events — the dump day itself, so the final row is same-day-incomplete or complete depending on extraction time).
- Single/few-timestamp tables: ar_internal_metadata (1 row, 2018-10-17), source_filters (1 row, 2026-10-11), space_roles (2 rows, 2026-07-20), ahoy_visits (61 rows — too small for any metric).
- Empty tables (7): bans, edit_suggestions, friendly_id_slugs, group_memberships, groups, groups_spaces, llm_interactions.
- Usage tables: widget_logs 2022-04→ (candidate for metric 2; its widget_name column is polluted with SQLi/XSS probe strings — real-world noise, irrelevant to the metric since action is uniform); ahoy_events 2023-08→ (candidate for metric 2); activities (2.85M audit rows) used only to bound historical reconstruction, not as a primary source, per Rule 2.
- events.start: 505 NULL, 13 junk years (0005–0029, 1970) — excluded from date-based metrics, documented.
- materials.status is misused (contains date-like strings; 9,978 rows = '2026-12-03') — not used by any metric.
- Audit-log incompleteness: creates are audited (53,541 distinct event ids) but destroys mostly aren't (424 audited vs ~35k missing) → alive-at-D reconstruction is impossible; every created_at-based historical count carries survivor bias.

e. Open questions for you

1. Metric 2 (Accesses): widget_logs, ahoy_events, or both? And confirm integer rounding (extract.py rejects non-integers there).
2. Metrics 4/5 (events windows): confirm "events in last 12 months" = by start date (took place) vs created_at (added); and "Past events" = cumulative created (my recommendation) vs start-already-passed.
3. Metric 11 (% scraped): events only, materials only, or combined? Precision (1 dp)?
4. Metrics 12/13/15/16 (history-less state): confirm the "null on all days except the final day" treatment, or would you prefer null everywhere / a documented constant on the final row only? For 15/16, which dead-link rule: "≥1 error row ever" (6,813 / 3,256) vs "latest check errored"?
5. Metric 8 (Learning Paths) and other small tables before their first row: emit 0 (feature didn't exist) or null (unknown)? I propose 0 from first-creation-date onward and null before, for every count metric — confirm.
6. Final day (2026-12-03) completeness: the dump was taken sometime after 23:27 UTC on 12-03; the 817 events created that day may be complete. Accept as-is?
7. "12 months" window: calendar months (D − 12 calendar months) or fixed 365 days? I propose calendar months via interval '12 months' semantics, documented.

f. Sparseness map (null / zero / number by date range)

┌────────────────────────────────────┬────────────────────────────────────┬─────────────────────────┬──────────────────────────────────────────┐
│               column               │           null (unknown)           │          zero           │                  number                  │
├────────────────────────────────────┼────────────────────────────────────┼─────────────────────────┼──────────────────────────────────────────┤
│ date                               │ —                                  │ —                       │ 2016-03-04 → 2026-12-03 (3,927 rows)     │
├────────────────────────────────────┼────────────────────────────────────┼─────────────────────────┼──────────────────────────────────────────┤
│ Accesses                           │ until 2022-04-14 (widget_logs) or  │ early low-traffic       │ from coverage start                      │
│                                    │ 2023-08-19 (ahoy)                  │ months possible         │                                          │
├────────────────────────────────────┼────────────────────────────────────┼─────────────────────────┼──────────────────────────────────────────┤
│ Upcoming events                    │ —                                  │ possibly none early     │ 2016-03-05 → (start-date based; survivor │
│                                    │                                    │                         │  bias post-2021 purge)                   │
├────────────────────────────────────┼────────────────────────────────────┼─────────────────────────┼──────────────────────────────────────────┤
│ Events in last 12 months           │ —                                  │ —                       │ from 2016 (undercounted after the        │
│                                    │                                    │                         │ unknown 2021 purge date)                 │
├────────────────────────────────────┼────────────────────────────────────┼─────────────────────────┼──────────────────────────────────────────┤
│ Past events                        │ —                                  │ —                       │ from 2016-03-05 (same bias)              │
├────────────────────────────────────┼────────────────────────────────────┼─────────────────────────┼──────────────────────────────────────────┤
│ Materials in last 12 months        │ —                                  │ 2016 sparse             │ from first material                      │
├────────────────────────────────────┼────────────────────────────────────┼─────────────────────────┼──────────────────────────────────────────┤
│ Materials / Learning Paths /       │ before first row (LP: 2024-11-27)  │ before first row if you │ from first row                           │
│ Content providers / Nodes          │                                    │  choose 0               │                                          │
├────────────────────────────────────┼────────────────────────────────────┼─────────────────────────┼──────────────────────────────────────────┤
│ % scraped content                  │ —                                  │ —                       │ from 2016-03-05                          │
├────────────────────────────────────┼────────────────────────────────────┼─────────────────────────┼──────────────────────────────────────────┤
│ Users with linked ORCID            │ all days but final                 │ —                       │ final day only (402) per Q4              │
├────────────────────────────────────┼────────────────────────────────────┼─────────────────────────┼──────────────────────────────────────────┤
│ Materials crediting ORCID          │ before 2026-04-03                  │ —                       │ 2026-04-03 → (backfill caveat)           │
├────────────────────────────────────┼────────────────────────────────────┼─────────────────────────┼──────────────────────────────────────────┤
│ Uptime                             │ - on all rows (Rule 3)             │ —                       │ —                                        │
├────────────────────────────────────┼────────────────────────────────────┼─────────────────────────┼──────────────────────────────────────────┤
│ Events / Materials with dead links │ all days but final (proposed)      │ —                       │ final day only per Q4                    │
└────────────────────────────────────┴────────────────────────────────────┴─────────────────────────┴──────────────────────────────────────────┘

Recoverability classification: exactly recoverable — Nodes, Content providers, Materials, Learning Paths counts (with survivor-bias caveat), % scraped (with immutability assumption), date column. Recoverable subject to stated assumptions — event date-window metrics (survivor bias), accesses (if you pick a source). Partially recoverable — ORCID metrics (final-day state only), dead links (current state only), Materials-crediting-ORCID (backfill dates). Not recoverable — Uptime (Rule 3), true alive-at-D event counts after the 2021 purge, historical ORCID-linkage dates.

---

Awaiting your answers to the open questions (and your go-ahead) before writing any SQL.

