"""Publish a short test summary as GitHub Actions annotations.

Annotations are visible on the workflow run page (and through the public
API) without opening the full log. Outside GitHub Actions nothing changes.
"""
import os

# Lines appended by tests (e.g. the UI smoke test) to include in the summary.
SUMMARY_LINES = []


def _clean(text):
    return " ".join(str(text).split())[:900]


def pytest_terminal_summary(terminalreporter):
    if os.getenv("GITHUB_ACTIONS") != "true":
        return
    stats = terminalreporter.stats
    counts = {k: len(stats.get(k, [])) for k in ("passed", "failed", "skipped", "error")}
    write = terminalreporter.write_line
    write("::notice title=pytest summary::" + ", ".join(f"{v} {k}" for k, v in counts.items()))
    for report in stats.get("skipped", []):
        reason = report.longrepr[-1] if isinstance(report.longrepr, tuple) else report.longrepr
        write(f"::warning title=Skipped {report.nodeid.split('::')[0]}::{_clean(reason)}")
    for line in SUMMARY_LINES:
        write("::notice title=App UI test::" + _clean(line))
