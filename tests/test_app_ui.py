"""End-to-end UI smoke test: runs the real Streamlit app headlessly.

Opens every page as Administrator and as HoD (demo mode), then takes all
five modules through generate -> request approval -> approve -> publish.
Every uncaught exception fails the test. Problems are also printed as
GitHub Actions annotations so they show up on the workflow run.
"""
import pytest

pytest.importorskip("ortools")
testing = pytest.importorskip("streamlit.testing.v1")

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TIMEOUT = 300
ADMIN = "🛠️ Enter as Administrator"
HOD = "✅ Enter as Head of Department"
MODULE_PAGES = [  # dependency order: seating before roster, timetable before workload
    "Academic Calendar",
    "Examination Seating",
    "Timetable Generator",
    "Invigilation Roster",
    "Faculty Workload",
]


class Driver:
    def __init__(self):
        self.at = testing.AppTest.from_file(str(ROOT / "app.py"), default_timeout=TIMEOUT)
        self.problems = []
        self.warnings = []
        self.visited = []

    def run(self, where):
        self.at.run(timeout=TIMEOUT)
        self.check(where)

    def check(self, where):
        for exc in self.at.exception:
            msg = f"{where}: {getattr(exc, 'value', exc)}"
            if msg not in self.problems:
                self.problems.append(msg)
                print(f"::error title=App exception::{msg}")
        for err in self.at.error:
            msg = f"{where}: {err.value}"
            if msg not in self.warnings:
                self.warnings.append(msg)
                print(f"::warning title=App error message::{msg}")

    def click(self, label, where):
        for button in self.at.button:
            if button.label == label and not button.disabled:
                button.click()
                self.run(f"{where} / click '{label}'")
                return True
        msg = f"{where}: button '{label}' not found or disabled"
        self.problems.append(msg)
        print(f"::error title=Missing step::{msg}")
        return False

    def tick(self, label, where):
        for box in self.at.checkbox:
            if box.label == label:
                if not box.value:
                    box.check()
                    self.run(f"{where} / tick '{label}'")
                return True
        return False

    def pages(self):
        radios = [r for r in self.at.radio if r.label == "Navigation"]
        return list(radios[0].options) if radios else []

    def go(self, page):
        radios = [r for r in self.at.radio if r.label == "Navigation"]
        if not radios or page not in radios[0].options:
            msg = f"page '{page}' not available"
            self.problems.append(msg)
            print(f"::error title=Missing page::{msg}")
            return False
        radios[0].set_value(page)
        self.run(f"page '{page}'")
        self.visited.append(page)
        return True

    def enter(self, role_button):
        if not any(b.label == role_button for b in self.at.button):
            self.click("Switch role", "sidebar")
        self.click(role_button, "login")


@pytest.fixture
def app(tmp_path, monkeypatch):
    import auth
    import storage

    db = tmp_path / "ui.db"
    monkeypatch.setattr(storage, "DB_PATH", db)
    monkeypatch.setattr(auth, "DB", db)
    try:
        import db_backup
        monkeypatch.setattr(db_backup, "DB_PATH", db)
    except ImportError:
        pass
    monkeypatch.setattr(auth, "ITERATIONS", 1000)
    import demo_seed
    monkeypatch.setattr(demo_seed, "_done", False)
    monkeypatch.setattr(auth, "_cloud_setup_key", None)
    for name in ("VIIT_DEMO_MODE", "VIIT_ADMIN_PASSWORD", "VIIT_HOD_PASSWORD", "GOOGLE_SHEET_ID"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(ROOT)
    return Driver()


def test_every_page_and_full_approval_flow(app):
    app.run("first load")
    assert any(b.label == ADMIN for b in app.at.button), "demo login buttons missing"

    app.enter(ADMIN)
    app.go("Approval & Publishing")
    seeded = [m for m in app.at.metric if m.label == "Published Modules"]
    from conftest import SUMMARY_LINES
    SUMMARY_LINES.append(
        "Demo setup on first start published: "
        f"{seeded[0].value if seeded else 'unknown'} of {len(MODULE_PAGES)} modules"
    )
    for page in app.pages():
        app.go(page)

    for page in MODULE_PAGES:
        app.enter(ADMIN)
        app.go(page)
        app.tick("I have reviewed the input data.", page)
        if not app.click("Validate & Generate Schedule", page):
            continue
        if not app.click("Request HoD Approval", page):
            continue

        app.enter(HOD)
        app.go("Approval & Publishing")
        app.click("Approve Schedule", f"HoD approve {page}")

        app.enter(ADMIN)
        app.go("Approval & Publishing")
        app.tick("I confirm publication of this approved schedule.", f"publish {page}")
        app.click("Publish Schedule", f"publish {page}")

    app.enter(HOD)
    for page in app.pages():
        app.go(page)

    app.enter(ADMIN)
    for page in app.pages():
        app.go(page)
    app.go("Approval & Publishing")

    published =[m for m in app.at.metric if m.label == "Published Modules"]
    report = "\n".join(app.problems)
    from conftest import SUMMARY_LINES
    SUMMARY_LINES.append(
        f"Visited {len(app.visited)} page views as Admin and HoD; "
        f"published modules: {published[0].value if published else 'unknown'} of {len(MODULE_PAGES)}; "
        f"exceptions: {len(app.problems)}; error messages shown: {len(app.warnings)}"
    )
    for warning in app.warnings[:5]:
        SUMMARY_LINES.append("Error message shown: " + warning)

    assert not app.problems, "UI problems:\n" + report
    if published:
        assert str(published[0].value) == str(len(MODULE_PAGES)), (
            f"expected {len(MODULE_PAGES)} published modules, got {published[0].value}; "
            "warnings:\n" + "\n".join(app.warnings)
        )
