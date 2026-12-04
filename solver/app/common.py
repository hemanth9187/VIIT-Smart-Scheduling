"""Shared helpers: turn rows read from Google Sheets (via n8n) into clean Python values.

Google Sheets rows arrive as a list of dicts. Headers may have odd casing or spaces,
numbers may arrive as strings, dates may be in several formats. Everything here is
forgiving so that a non-coder editing the sheet doesn't break the solver.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any, Iterable

DAY_NAMES = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]


def norm_key(k: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(k).strip().lower()).strip("_")


def clean_rows(rows: Iterable[dict] | None) -> list[dict]:
    """Normalise header names and drop fully empty rows (and n8n's row_number)."""
    out = []
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        nr = {norm_key(k): v for k, v in r.items() if norm_key(k) != "row_number"}
        if all(s(v) == "" for v in nr.values()):
            continue
        out.append(nr)
    return out


def s(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def to_int(v: Any, default: int | None = None) -> int | None:
    t = s(v)
    if t == "":
        return default
    try:
        return int(float(t))
    except ValueError:
        return default


def to_float(v: Any, default: float | None = None) -> float | None:
    t = s(v)
    if t == "":
        return default
    try:
        return float(t)
    except ValueError:
        return default


def to_bool(v: Any, default: bool = False) -> bool:
    t = s(v).lower()
    if t == "":
        return default
    return t in {"yes", "y", "true", "1", "on"}


def split_list(v: Any) -> list[str]:
    return [p.strip() for p in re.split(r"[;,/|]", s(v)) if p.strip()]


_DATE_FORMATS = [
    "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%Y/%m/%d",
    "%d-%b-%Y", "%d %b %Y", "%d-%B-%Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y",
    "%d-%b-%y", "%d/%m/%y",
]


def to_date(v: Any) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    t = s(v)
    if t == "":
        return None
    # Google Sheets serial number (days since 1899-12-30)
    if re.fullmatch(r"\d{5}(\.0+)?", t):
        return date(1899, 12, 30) + timedelta(days=int(float(t)))
    t = t.split("T")[0].split(" 00:00")[0]
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(t, fmt).date()
        except ValueError:
            continue
    return None


def iso(d: date | None) -> str:
    return d.isoformat() if d else ""


def day_code(d: date) -> str:
    return DAY_NAMES[d.weekday()]


def slot_rank(v) -> int:
    """FN (forenoon) before AN (afternoon)."""
    return 1 if s(v).upper().startswith("A") else 0


def settings_dict(rows: Iterable[dict] | None) -> dict[str, str]:
    """Settings tab is two columns: key | value."""
    out: dict[str, str] = {}
    for r in clean_rows(rows):
        k = norm_key(s(r.get("key") or r.get("setting") or ""))
        if k:
            out[k] = s(r.get("value"))
    return out


def issue(severity: str, message: str, **extra) -> dict:
    d = {"severity": severity, "message": message}
    d.update(extra)
    return d


def overall_status(issues: list[dict], infeasible: bool = False) -> str:
    if infeasible:
        return "INFEASIBLE"
    if any(i["severity"] == "error" for i in issues):
        return "ERROR"
    if any(i["severity"] == "warning" for i in issues):
        return "WARNINGS"
    return "OK"


def issues_text(issues: list[dict], limit: int = 40) -> str:
    if not issues:
        return "No issues found."
    lines = [f"[{i['severity'].upper()}] {i['message']}" for i in issues[:limit]]
    if len(issues) > limit:
        lines.append(f"... and {len(issues) - limit} more")
    return "\n".join(lines)
