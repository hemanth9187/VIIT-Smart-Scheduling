"""Module 1 - Academic Calendar Planner: build the day-by-day semester calendar and flag clashes."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import timedelta

from .common import (clean_rows, day_code, iso, issue, issues_text, overall_status,
                     s, settings_dict, to_bool, to_date, to_int)


def check_calendar(payload: dict) -> dict:
    settings = settings_dict(payload.get("settings"))
    phases = clean_rows(payload.get("phases"))
    holidays = clean_rows(payload.get("holidays"))
    events = clean_rows(payload.get("events"))
    issues: list[dict] = []

    min_days = to_int(settings.get("min_instruction_days"), 90)
    second_sat = to_bool(settings.get("second_saturday_holiday"), True)
    weekly_off = [d.strip().upper()[:3] for d in (settings.get("weekly_off") or "SUN").split(",") if d.strip()]

    # ---- phases ----
    parsed_phases = []
    for p in phases:
        name = s(p.get("phase"))
        cat = s(p.get("category")).capitalize() or "Instruction"
        a, b = to_date(p.get("start_date")), to_date(p.get("end_date"))
        if not a or not b:
            issues.append(issue("error", f"Phase '{name}' has a missing or unreadable start/end date."))
            continue
        if b < a:
            issues.append(issue("error", f"Phase '{name}' ends ({iso(b)}) before it starts ({iso(a)})."))
            continue
        parsed_phases.append({"phase": name, "category": cat, "start": a, "end": b})

    if not parsed_phases:
        issues.append(issue("error", "No valid rows in Academic_Phases. Add at least the instruction period."))
        return _result(issues, [], {}, infeasible=False)

    sem_start = min(p["start"] for p in parsed_phases)
    sem_end = max(p["end"] for p in parsed_phases)

    # overlapping exam/break phases
    special = [p for p in parsed_phases if p["category"] in ("Exam", "Break")]
    for i, p in enumerate(special):
        for q in special[i + 1:]:
            if p["start"] <= q["end"] and q["start"] <= p["end"]:
                issues.append(issue("error", f"'{p['phase']}' ({iso(p['start'])} to {iso(p['end'])}) overlaps "
                                              f"'{q['phase']}' ({iso(q['start'])} to {iso(q['end'])})."))

    # ---- holidays ----
    hol = {}
    for h in holidays:
        d = to_date(h.get("date"))
        if not d:
            issues.append(issue("warning", f"Holiday '{s(h.get('name'))}' has an unreadable date, skipped."))
            continue
        hol[d] = s(h.get("name")) or "Holiday"

    # ---- events ----
    ev_by_date = defaultdict(list)
    for e in events:
        a = to_date(e.get("start_date") or e.get("date"))
        b = to_date(e.get("end_date")) or a
        name = s(e.get("event_name") or e.get("event"))
        if not a:
            issues.append(issue("warning", f"Event '{name}' has an unreadable date, skipped."))
            continue
        d = a
        while d <= b:
            ev_by_date[d].append({"name": name, "type": s(e.get("type"))})
            d += timedelta(days=1)

    # ---- build calendar ----
    rows = []
    instr_by_weekday = Counter()
    counts = Counter()
    d = sem_start
    while d <= sem_end:
        dc = day_code(d)
        in_phase = [p for p in parsed_phases if p["start"] <= d <= p["end"]]
        exam = next((p for p in in_phase if p["category"] == "Exam"), None)
        brk = next((p for p in in_phase if p["category"] == "Break"), None)
        is_second_sat = second_sat and dc == "SAT" and 8 <= d.day <= 14
        off_reason = None
        if d in hol:
            off_reason = hol[d]
        elif dc in weekly_off:
            off_reason = "Weekly off"
        elif is_second_sat:
            off_reason = "Second Saturday"

        if brk:
            day_type, label = "Break", brk["phase"]
        elif off_reason and exam:
            day_type, label = "Holiday", off_reason
            if d in hol:
                issues.append(issue("error", f"{iso(d)} ({dc}) is a holiday ({hol[d]}) but falls inside "
                                              f"'{exam['phase']}'. Shift the exam window or confirm no exam that day.",
                                    date=iso(d)))
        elif off_reason:
            day_type, label = "Holiday", off_reason
        elif exam:
            day_type, label = "Exam", exam["phase"]
        elif in_phase:
            day_type, label = "Instruction", "Class work"
        else:
            day_type, label = "Gap", "Not covered by any phase"
            issues.append(issue("warning", f"{iso(d)} is not covered by any phase in Academic_Phases."))

        evs = ev_by_date.get(d, [])
        if evs:
            names = ", ".join(e["name"] for e in evs)
            if len(evs) > 1:
                issues.append(issue("warning", f"{iso(d)}: more than one event on the same day ({names})."))
            if day_type == "Exam":
                issues.append(issue("error", f"{iso(d)}: event '{names}' clashes with '{label}'.", date=iso(d)))
            elif day_type == "Holiday":
                issues.append(issue("info", f"{iso(d)}: event '{names}' is on a holiday ({label}). OK if intended."))
            elif day_type == "Break":
                issues.append(issue("info", f"{iso(d)}: event '{names}' is during the break."))

        if day_type == "Instruction":
            instr_by_weekday[dc] += 1
        counts[day_type] += 1
        rows.append({
            "date": iso(d), "day": dc, "day_type": day_type, "label": label,
            "events": ", ".join(e["name"] for e in evs),
        })
        d += timedelta(days=1)

    # Events outside the semester
    for ed in sorted(ev_by_date):
        if ed < sem_start or ed > sem_end:
            issues.append(issue("warning", f"Event on {iso(ed)} is outside the semester ({iso(sem_start)} to {iso(sem_end)})."))

    instr = counts["Instruction"]
    if instr < min_days:
        issues.append(issue("error", f"Only {instr} instruction days; the minimum is {min_days}. "
                                      f"Short by {min_days - instr} days."))
    if instr_by_weekday:
        lo, hi = min(instr_by_weekday.values()), max(instr_by_weekday.values())
        if hi - lo >= 3:
            lo_day = min(instr_by_weekday, key=instr_by_weekday.get)
            hi_day = max(instr_by_weekday, key=instr_by_weekday.get)
            issues.append(issue("warning", f"Weekday imbalance: {hi_day} has {hi} class days but {lo_day} only {lo}. "
                                            f"Subjects heavy on {lo_day} lose hours; consider a compensatory working day."))

    stats = {
        "semester_start": iso(sem_start), "semester_end": iso(sem_end),
        "instruction_days": instr, "exam_days": counts["Exam"], "holidays": counts["Holiday"],
        "break_days": counts["Break"], "min_instruction_days": min_days,
        "instruction_days_by_weekday": dict(instr_by_weekday),
        "phases": [{"phase": p["phase"], "category": p["category"], "start": iso(p["start"]), "end": iso(p["end"])}
                   for p in sorted(parsed_phases, key=lambda x: x["start"])],
    }
    return _result(issues, rows, stats)


def _result(issues, rows, stats, infeasible=False):
    status = overall_status(issues, infeasible)
    head = (f"Calendar {stats.get('semester_start', '?')} to {stats.get('semester_end', '?')}: "
            f"{stats.get('instruction_days', 0)} instruction days, {stats.get('exam_days', 0)} exam days, "
            f"{stats.get('holidays', 0)} holidays.") if stats else "Calendar could not be built."
    return {
        "module": "calendar", "status": status, "stats": stats, "issues": issues,
        "summary_text": head + "\n" + issues_text([i for i in issues if i["severity"] != "info"]),
        "calendar_rows": rows,
    }
