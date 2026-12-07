#!/usr/bin/env python3
r"""Step 1: extract PII-free column projections from the PostgreSQL text dump.

Reads tess_redacted.sql (PostgreSQL COPY ... FROM stdin text format), locates
the COPY block for each table we need, and writes the selected columns to
tess_work/extracted/<table>.tsv as plain tab-separated files.

Conventions
-----------
* PostgreSQL text-format NULL ("\N") is preserved verbatim as the two
  characters \N in the output TSVs. Downstream steps treat it as NULL.
* Embedded tabs/newlines/backslashes inside COPY fields are escaped by
  PostgreSQL (\t, \n, \\), so raw dump lines never contain an unescaped
  tab inside a field: splitting a raw line on tabs is safe.
* Only columns needed by the feed are extracted. Personal/sensitive values
  (ORCID identifiers, emails, names, IPs, user agents, slugs) are never
  written out; the ORCID columns are reduced to a 0/1 "linked" flag at
  extraction time.
* Column selection is by NAME parsed from each COPY header line, so the
  script keeps working if column order changes in a future dump.

Usage:  python3 extract_tables.py [path-to-dump]
        (default: ../tess_redacted.sql relative to this script)
"""

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DUMP = os.path.join(HERE, os.pardir, "tess_redacted.sql")
OUT_DIR = os.path.join(HERE, "extracted")

COPY_RE = re.compile(r"^COPY public\.([a-z_]+) \((.*)\) FROM stdin;\s*$")

# table -> list of wanted output columns.
# A column whose name ends in "_flag" is computed: 1 if the source column
# is neither \N nor empty, else 0.
WANTED = {
    "events": ["start", "end", "created_at", "scraper_record"],
    "materials": ["id", "created_at", "scraper_record"],
    "learning_paths": ["created_at"],
    "content_providers": ["created_at"],
    "nodes": ["created_at"],
    "profiles": ["user_id", "orcid_flag"],
    "people": ["orcid_flag", "resource_type", "resource_id"],
    "link_monitors": ["lcheck_id", "lcheck_type", "code"],
    "widget_logs": ["created_at"],
}

# Any wanted column whose name ends in "_flag" is reduced to 0/1 on write
# (PII containment): 1 if the source value is neither \N nor empty, else 0.


def main(argv):
    dump_path = argv[1] if len(argv) > 1 else DEFAULT_DUMP
    if not os.path.exists(dump_path):
        sys.exit("error: dump not found: %s" % dump_path)
    os.makedirs(OUT_DIR, exist_ok=True)

    state = {}  # table -> dict(idx={name:1-based pos}, cols=[...], fh, n)
    totals = {}

    with open(dump_path, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.rstrip("\n")
            m = COPY_RE.match(line)
            if m:
                # close any previous block
                for t in list(state):
                    if state[t]["fh"] is not None:
                        state[t]["fh"].close()
                tbl, collist = m.group(1), m.group(2)
                cols = [c.strip().strip('"') for c in collist.split(",")]
                if tbl in WANTED:
                    want = WANTED[tbl]
                    idx = {name: i + 1 for i, name in enumerate(cols)}
                    missing = [w for w in want
                               if (w[:-len("_flag")]
                                   if w.endswith("_flag") else w) not in idx]
                    if missing:
                        sys.exit("error: table %s lacks columns %s"
                                 % (tbl, missing))
                    path = os.path.join(OUT_DIR, tbl + ".tsv")
                    out = open(path, "w", encoding="utf-8", newline="")
                    header = want[:]
                    out.write("\t".join(header) + "\n")
                    state[tbl] = {"idx": idx, "want": want, "fh": out, "n": 0}
                else:
                    state[tbl] = {"idx": None, "want": None, "fh": None, "n": 0}
                continue
            if line == "\\.":
                for t in list(state):
                    if state[t]["fh"] is not None:
                        state[t]["fh"].close()
                        totals[t] = state[t]["n"]
                    state[t] = {"idx": None, "want": None, "fh": None, "n": 0}
                continue
            active = [t for t, s in state.items() if s["fh"] is not None]
            if not active:
                continue
            tbl = active[0]
            s = state[tbl]
            fields = line.split("\t")
            idx = s["idx"]
            buf = []
            for w in s["want"]:
                base = w[:-len("_flag")] if w.endswith("_flag") else w
                pos = idx[base]
                v = fields[pos - 1] if pos - 1 < len(fields) else "\\N"
                if w.endswith("_flag"):
                    v = "1" if v not in ("\\N", "") else "0"
                buf.append(v)
            s["fh"].write("\t".join(buf) + "\n")
            s["n"] += 1

    print("extracted row counts:")
    ok = True
    for tbl in WANTED:
        n = totals.get(tbl, 0)
        print("  %-20s %d" % (tbl, n))
        if n == 0:
            ok = False
    if not ok:
        sys.exit("error: at least one table extracted zero rows")
    print("done -> %s" % OUT_DIR)


if __name__ == "__main__":
    main(sys.argv)