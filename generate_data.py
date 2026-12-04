#!/usr/bin/env python3
"""Generate synthetic TeSS statistics feed data.

IMPORTANT: the CSV schema below is an ASSUMED synthetic layout, not a
confirmed specification of the actual ELIXIR TeSS feed. It exists so the
exporter and dashboard can be demonstrated end to end. A compatible real
CSV (same header names, one daily row per snapshot) can be substituted
without changing the exporter or the dashboard.

The generator is intentionally independent of the exporter: it only
writes ``data.csv`` using the standard library.

Assumed CSV layout (wide format, one row per daily snapshot):

    date,Accesses per month (avg),Upcoming events,Events in last 12
    months,Past events,Materials in last 12 months,Materials,Learning
    Paths,Content providers,Nodes,% scraped content,Users with linked
    ORCID,Materials crediting someone with an ORCID,Uptime,Events with
    dead links,Materials with dead links

Data properties:
  * Daily snapshots for 18+ months ending on 2026-12-03.
  * Fixed random seed, so regeneration is repeatable.
  * ISO dates (YYYY-MM-DD), non-negative integer counts, numeric
    percentages between 0 and 100 (not fractions).
  * Cumulative totals (Past events, Materials, ...) generally grow.
  * Rolling counts (last-12-months figures) and upcoming events
    fluctuate day to day.
  * Subset counts stay within their totals (e.g. dead-link counts are
    no larger than the corresponding totals).
  * Some uptime values are unavailable and represented by ``-``, as in
    the supplied notes.
"""

import csv
import datetime
import random

SEED = 20261203
END_DATE = datetime.date(2026, 12, 3)
NUM_DAYS = 549  # 2025-06-03 .. 2026-12-03 inclusive (18 months + 1 day)
OUTPUT = "data.csv"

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


def clamp(value, lo, hi):
    return max(lo, min(hi, value))


def generate():
    rng = random.Random(SEED)

    # Starting (2025-06-03) levels; the exact numbers are illustrative.
    past_events = 12400
    materials = 2600
    learning_paths = 11
    content_providers = 79
    nodes = 21
    users_orcid = 0
    orcid_crediting = 240
    accesses = 3200.0
    scraped = 88.5
    uptime_days_down = 0  # days remaining in a synthetic "monitoring gap"

    rows = []
    start = END_DATE - datetime.timedelta(days=NUM_DAYS - 1)
    for i in range(NUM_DAYS):
        date = start + datetime.timedelta(days=i)

        # Cumulative totals: generally grow.
        past_events += rng.randint(1, 5) + (3 if date.weekday() >= 3 else 0)
        if rng.random() < 0.02:
            past_events += rng.randint(5, 30)  # occasional import batch
        materials += rng.randint(0, 4)
        if rng.random() < 0.01:
            materials += rng.randint(3, 15)

        # Rolling twelve-month counts: fluctuate, stay below totals.
        events_12m = clamp(
            int(880 + 130 * (i / 57) ** 0.4 + 90 * (i % 365) / 365
                + rng.randint(-45, 45)),
            0, past_events,
        )
        materials_12m = clamp(
            int(740 + 60 * (i / 57) ** 0.4 + 70 * ((i + 120) % 365) / 365
                + rng.randint(-35, 35)),
            0, materials,
        )

        # Upcoming events: fluctuate, weekly rhythm.
        upcoming = clamp(
            int(300 + 200 * (i % 14) / 14 + 120 * ((i % 7) / 7)
                + rng.randint(-70, 70)),
            0, 10000,
        )

        # Slowly drifting figures.
        accesses = clamp(accesses + rng.uniform(-35, 50), 2000, 9000)
        scraped = clamp(scraped + rng.uniform(-0.3, 0.35), 85.0, 97.0)
        if rng.random() < 0.012:
            learning_paths += 1
        if rng.random() < 0.02:
            content_providers += 1
        if i in (90, 300):
            nodes += 1
        if rng.random() < 0.045:
            users_orcid += 1
        orcid_crediting = clamp(
            orcid_crediting + rng.choice([0, 0, 0, 1, 1, 2]), 0, materials)

        # Uptime: mostly available, with gaps represented as "-".
        if uptime_days_down > 0:
            uptime_days_down -= 1
            uptime = "-"
        elif rng.random() < 0.03:
            uptime = "-"
            uptime_days_down = rng.randint(0, 3)
        else:
            uptime = "%.2f" % clamp(98.2 + rng.random() * 1.7, 90.0, 100.0)

        rows.append([
            date.isoformat(),
            int(round(accesses)),
            upcoming,
            events_12m,
            past_events,
            materials_12m,
            materials,
            learning_paths,
            content_providers,
            nodes,
            "%.1f" % scraped,
            users_orcid,
            orcid_crediting,
            uptime,
            rng.randint(0, 14),
            rng.randint(3, 18),
        ])
    return rows


def main():
    rows = generate()
    with open(OUTPUT, "w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(HEADERS)
        writer.writerows(rows)
    print("Wrote %s: %d snapshots from %s to %s (seed=%d)"
          % (OUTPUT, len(rows), rows[0][0], rows[-1][0], SEED))


if __name__ == "__main__":
    main()
