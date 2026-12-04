#!/usr/bin/env python3
"""Browser verification of the dashboard using geckodriver + raw W3C
WebDriver JSON over HTTP (no selenium dependency).

Prerequisite: a local server already serving public/ on 127.0.0.1:8000:

    python3 -m http.server 8000 --bind 127.0.0.1 --directory public

Reads the independently computed expectations from tests/expected.json
and asserts the rendered page matches them.

Checks performed:
  * default range values vs expected (all cards, month-on-month text)
  * page loaded without uncaught JS errors
  * single-day range selects exactly that snapshot
  * reversed range is rejected with a message, data unchanged
  * out-of-range selection shows the no-data state
  * "All available dates" preset values
  * fixture: zero-baseline month-on-month -> "No baseline last month"
  * fixture: missing prior month -> "No baseline last month", null
    uptime -> "—"
  * captures tests/screenshot.png of the default view
"""

import base64
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXPECT = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                    "expected.json")))
GECKODRIVER = shutil.which("geckodriver") or "/snap/bin/geckodriver"
DRIVER_PORT = 4444
BASE = "http://127.0.0.1:8000"
PCTS = {"uptime", "pct_scraped_content"}

PASS, FAIL = [], []


def check(name, condition, detail=""):
    (PASS if condition else FAIL).append(name)
    print(("  ok  " if condition else "  FAIL") + "  " + name
          + ("" if condition else "  [" + str(detail) + "]"))


class DriverError(Exception):
    pass


class W3C:
    def __init__(self, port):
        self.base = "http://127.0.0.1:%d" % port
        deadline = time.time() + 30
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(self.base + "/status", timeout=2) as r:
                    if r.status == 200:
                        return
            except (urllib.error.URLError, ConnectionError, OSError):
                time.sleep(0.3)
        raise DriverError("geckodriver did not become ready")

    def call(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                payload = json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            try:
                payload = json.loads(e.read().decode())
            except Exception:
                payload = {}
            raise DriverError("%s %s -> %s: %s"
                              % (method, path, e.code, payload.get("value", payload)))
        value = payload.get("value", payload)
        if isinstance(value, dict) and "error" in value:
            raise DriverError("%s %s -> %s" % (method, path, value))
        return value

    def execute(self, script, args=None):
        return self.call("POST", "/session/%s/execute/sync" % self.session,
                         {"script": script, "args": args or []})

    def new_session(self):
        v = self.call("POST", "/session", {"capabilities": {
            "alwaysMatch": {"browserName": "firefox",
                            "moz:firefoxOptions": {"args": ["-headless"]}},
            "firstMatch": [{}]}})
        self.session = v.get("sessionId") or v.get("sessionId")
        if not self.session:
            raise DriverError("no session id in %r" % v)
        try:
            self.call("PUT", "/session/%s/window/rect" % self.session,
                      {"width": 1440, "height": 900})
        except DriverError:
            pass
        return self.session


def fmt_expected(key, value):
    if value is None:
        return "—"
    if key in PCTS:
        text = ("%d" % value) if float(value) == int(value) else ("%.1f" % value)
        return text + "%"
    return "{:,}".format(value)


def wait_for(driver, js, timeout=25):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = driver.execute(js)
        if last:
            return last
        time.sleep(0.4)
    return last


# NOTE: geckodriver executes this as a function body, so it needs `return`.
JS_CARD_VALUES = """
return JSON.stringify({
  materials: document.getElementById("v-materials").textContent,
  past_events: document.getElementById("v-past_events").textContent,
  uptime: document.getElementById("v-uptime").textContent,
  nodes: document.getElementById("v-nodes").textContent,
  content_providers: document.getElementById("v-content_providers").textContent,
  accesses_per_month_avg: document.getElementById("v-accesses_per_month_avg").textContent,
  materials_last_12_months: document.getElementById("v-materials_last_12_months").textContent,
  upcoming_events: document.getElementById("v-upcoming_events").textContent,
  learning_paths: document.getElementById("v-learning_paths").textContent,
  events_last_12_months: document.getElementById("v-events_last_12_months").textContent,
  pct_scraped_content: document.getElementById("v-pct_scraped_content").textContent,
  users_with_linked_orcid: document.getElementById("v-users_with_linked_orcid").textContent,
  materials_crediting_orcid: document.getElementById("v-materials_crediting_orcid").textContent,
  events_with_dead_links: document.getElementById("v-events_with_dead_links").textContent,
  materials_with_dead_links: document.getElementById("v-materials_with_dead_links").textContent,
  d_materials: document.getElementById("d-materials").textContent,
  d_past_events: document.getElementById("d-past_events").textContent,
  asof: document.getElementById("asof").textContent,
  errors: window.__dashboardErrors,
});
"""


def assert_range(driver, label, exp):
    got = json.loads(driver.execute(JS_CARD_VALUES))
    check("%s: no uncaught JS errors" % label, got["errors"] == [], got["errors"])
    if exp.get("noData"):
        return got
    bad = []
    for key, value in exp["values"].items():
        want = fmt_expected(key, value)
        if got.get(key) != want:
            bad.append("%s: got %r want %r" % (key, got.get(key), want))
    check("%s: all metric cards match independently computed values" % label,
          not bad, "; ".join(bad))
    for key in ("materials", "past_events"):
        check("%s: MoM for %s matches" % (label, key),
              mom_matches(exp["mom"][key], got["d_" + key]),
              "got %r want %r" % (got["d_" + key], exp["mom"][key]))
    return got


def mom_matches(expected, got):
    m = re.search(r"(Up|Down) ([0-9]+(?:\.[0-9])?)%", expected or "")
    if not m:
        return got == expected
    gm = re.search(r"(Up|Down) ([0-9]+(?:\.[0-9])?)%", got or "")
    if not gm or gm.group(1) != m.group(1):
        return False
    return abs(float(gm.group(2)) - float(m.group(2))) <= 0.06


def apply_custom(driver, start, end):
    # Real user flow: open the panel (if closed), type dates via the native
    # inputs (firing change events, exactly like the UI does), click Apply —
    # WITHOUT touching the preset select. The page must treat typed dates as
    # a custom range even if the preset still reads e.g. "This year to date".
    driver.execute(
        "var panel = document.getElementById('rangePanel');"
        "if (panel.hidden) document.getElementById('rangeBtn').click();"
        "var s = document.getElementById('startDate');"
        "var e = document.getElementById('endDate');"
        "s.value = %s; s.dispatchEvent(new Event('change'));"
        "e.value = %s; e.dispatchEvent(new Event('change'));"
        "document.getElementById('applyBtn').click();"
        % (json.dumps(start), json.dumps(end)))
    time.sleep(0.4)


def main():
    if not os.path.exists(GECKODRIVER):
        print("geckodriver not found; skipping browser checks")
        return 2

    try:
        urllib.request.urlopen(BASE + "/results.json", timeout=2)
    except Exception as exc:
        print("no server at %s — start it first: "
              "python3 -m http.server 8000 --bind 127.0.0.1 --directory public" % BASE,
              file=sys.stderr)
        return 2

    proc = subprocess.Popen([GECKODRIVER, "--port", str(DRIVER_PORT), "--log", "warn"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    driver = W3C(DRIVER_PORT)
    try:
        driver.new_session()
        driver.call("POST", "/session/%s/url" % driver.session,
                    {"url": BASE + "/dashboard.html"})
        loaded = wait_for(driver,
                          "var el = document.getElementById('v-materials');"
                          " return (el && el.textContent !== '—')"
                          " || !!document.querySelector('.banner');")
        check("page rendered with data (default range)", bool(loaded))

        # Default range = This year to date (anchored to latest data date).
        got = assert_range(driver, "default (YTD)", EXPECT["default"])

        # Screenshot of the default state for visual comparison.
        shot = driver.call("GET", "/session/%s/screenshot" % driver.session)
        shot_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                 "screenshot.png")
        with open(shot_path, "wb") as f:
            f.write(base64.b64decode(shot))
        print("  ok    screenshot saved: %s" % shot_path)

        # Single-day range.
        sd = EXPECT["singleDay"]
        apply_custom(driver, sd["start"], sd["end"])
        got = assert_range(driver, "single-day %s" % sd["start"], sd)
        check("single-day: as-of line names that snapshot",
              got["asof"].find("15 May 2026") != -1, got["asof"])

        # Reversed range must be rejected, leaving data unchanged.
        before = got["materials"]
        apply_custom(driver, "2026-12-01", "2026-01-01")
        state = driver.execute(
            "return JSON.stringify({msg: document.getElementById('rangeMsg').textContent,"
            " hidden: document.getElementById('rangeMsg').hidden,"
            " panelHidden: document.getElementById('rangePanel').hidden,"
            " materials: document.getElementById('v-materials').textContent});")
        state = json.loads(state)
        check("reversed range: clear error shown, panel stays open, data unchanged",
              state["hidden"] is False
              and "before the end date" in state["msg"]
              and state["materials"] == before
              and state["panelHidden"] is False, state)

        # No-data range.
        apply_custom(driver, "2020-01-01", "2020-12-31")
        state = driver.execute(
            "return JSON.stringify({contentHidden: document.getElementById('content').hidden,"
            " banner: document.getElementById('stateRoot').textContent});")
        state = json.loads(state)
        check("out-of-range selection: no-data state shown, cards hidden",
              state["contentHidden"] is True and "No snapshots" in state["banner"], state)

        # "All available dates" preset.
        driver.execute("document.getElementById('preset').value='all';"
                       "document.getElementById('applyBtn').click();")
        time.sleep(0.4)
        assert_range(driver, "all dates", EXPECT["all"])

        # Last 12 months preset.
        driver.execute("document.getElementById('preset').value='12m';"
                       "document.getElementById('applyBtn').click();")
        time.sleep(0.4)
        assert_range(driver, "last 12 months", EXPECT["twelveMonths"])

        check("no uncaught JS errors after all interactions",
              json.loads(driver.execute(JS_CARD_VALUES))["errors"] == [])

        # ---- Fixture checks: zero / missing baselines, null uptime ----
        check_fixtures(driver)
    finally:
        try:
            driver.call("DELETE", "/session/%s" % driver.session)
        except DriverError:
            pass
        proc.terminate()
        proc.wait(timeout=10)

    print()
    print("PASS: %d   FAIL: %d" % (len(PASS), len(FAIL)))
    if FAIL:
        for f in FAIL:
            print("  -", f)
        return 1
    return 0


def check_fixtures(driver):
    print("== fixture pages (zero/missing baseline, null uptime) ==")
    with tempfile.TemporaryDirectory() as tmp:
        header = ("date,Accesses per month (avg),Upcoming events,"
                  "Events in last 12 months,Past events,Materials in last 12 months,"
                  "Materials,Learning Paths,Content providers,Nodes,% scraped content,"
                  "Users with linked ORCID,Materials crediting someone with an ORCID,"
                  "Uptime,Events with dead links,Materials with dead links")
        # Zero baseline in the previous month.
        zero_csv = os.path.join(tmp, "zero.csv")
        with open(zero_csv, "w") as f:
            f.write(header + "\n")
            f.write("2026-11-28,100,10,10,100,50,0,1,1,1,90.0,0,0,-,0,0\n")
            f.write("2026-12-03,120,12,12,110,60,100,1,1,1,91.5,1,5,99.5,1,1\n")

        # Missing prior month entirely; current uptime is "-".
        missing_csv = os.path.join(tmp, "missing.csv")
        with open(missing_csv, "w") as f:
            f.write(header + "\n")
            f.write("2026-12-03,120,12,12,110,60,100,1,1,1,91.5,1,5,-,1,1\n")

        servers = []
        for port, csvpath in ((8001, zero_csv), (8002, missing_csv)):
            pdir = os.path.join(tmp, "pub%d" % port)
            os.makedirs(pdir)
            subprocess.run([sys.executable, os.path.join(ROOT, "extract.py"),
                            csvpath, "-o", os.path.join(pdir, "results.json")],
                           check=True, cwd=tmp, capture_output=True)
            shutil.copy(os.path.join(ROOT, "public", "dashboard.html"),
                        os.path.join(pdir, "dashboard.html"))
            srv = subprocess.Popen(
                [sys.executable, "-m", "http.server", str(port),
                 "--bind", "127.0.0.1", "--directory", pdir],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            servers.append(srv)
            deadline = time.time() + 15
            while time.time() < deadline:
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=1):
                        break
                except OSError:
                    time.sleep(0.2)

        try:
            base_zero = "http://127.0.0.1:8001"
            driver.call("POST", "/session/%s/url" % driver.session,
                        {"url": base_zero + "/dashboard.html"})
            wait_for(driver,
                     "var el = document.getElementById('v-materials');"
                     " return (el && el.textContent !== '—');")
            time.sleep(0.3)
            d = driver.execute(
                "return document.getElementById('d-materials').textContent;").strip()
            check("zero-baseline month: MoM shows 'No baseline last month'",
                  d == "No baseline last month", d)
            uptime = driver.execute(
                "return document.getElementById('v-uptime').textContent;").strip()
            check("zero-baseline fixture: current uptime renders",
                  uptime == "99.5%", uptime)

            driver.call("POST", "/session/%s/url" % driver.session,
                        {"url": "http://127.0.0.1:8002/dashboard.html"})
            wait_for(driver,
                     "var el = document.getElementById('v-materials');"
                     " return (el && el.textContent !== '—');")
            time.sleep(0.3)
            d = driver.execute(
                "return document.getElementById('d-materials').textContent;").strip()
            check("missing prior month: MoM shows 'No baseline last month'",
                  d == "No baseline last month", d)
            uptime = driver.execute(
                "return document.getElementById('v-uptime').textContent;").strip()
            check("null uptime renders as '—' (not 0)", uptime == "—", uptime)
            errors = driver.execute("return window.__dashboardErrors;")
            check("fixture pages: no uncaught JS errors", errors == [], errors)
            return True
        finally:
            for srv in servers:
                srv.terminate()
                srv.wait(timeout=10)


if __name__ == "__main__":
    sys.exit(main())
