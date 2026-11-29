"""Check how the weekly Search Console check sorts inspection results."""

import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from search_console_check import classify  # noqa: E402

NOW = datetime(2026, 11, 26, tzinfo=timezone.utc)
URL = "https://ailab.gc.cuny.edu/docs/stem-splitter/"


def status(**fields):
    return {"indexStatusResult": fields}


def main():
    assert classify(URL, status(verdict="PASS", googleCanonical=URL, userCanonical=URL), NOW) == (None, None)

    problem, _ = classify(URL, status(verdict="NEUTRAL", userCanonical=URL,
                                      googleCanonical="https://ailab.gc.cuny.edu/stem-splitter-docs/"), NOW)
    assert problem and "stem-splitter-docs" in problem

    # A problem alerts and names the state Google reported.
    for fields, state in (({"pageFetchState": "NOT_FOUND"}, "NOT_FOUND"),
                          ({"pageFetchState": "SOFT_404"}, "SOFT_404"),
                          ({"indexingState": "BLOCKED_BY_META_TAG"}, "BLOCKED_BY_META_TAG"),
                          ({"robotsTxtState": "DISALLOWED"}, "DISALLOWED")):
        problem, note = classify(URL, status(verdict="FAIL", **fields), NOW)
        assert problem and state in problem and note is None, (fields, problem, note)

    # Not reached yet, or crawled recently: listed, no alert.
    assert classify(URL, status(verdict="NEUTRAL", coverageState="Discovered - currently not indexed"), NOW) == (
        None, "Discovered - currently not indexed")
    recent = status(verdict="NEUTRAL", coverageState="Crawled - currently not indexed",
                    lastCrawlTime="2026-11-24T04:00:00Z")
    problem, note = classify(URL, recent, NOW)
    assert problem is None and "Crawled - currently not indexed" in note and "2026-11-24" in note, note

    # Crawled more than 30 days ago and still left out: alert.
    stale = status(verdict="NEUTRAL", coverageState="Crawled - currently not indexed",
                   lastCrawlTime="2026-10-01T04:00:00Z")
    problem, note = classify(URL, stale, NOW)
    assert problem and "Crawled - currently not indexed" in problem and "2026-10-01" in problem and note is None, problem
    print("PASS Search Console classification")


if __name__ == "__main__":
    main()
