"""Module 4 - Seating Plan & Room Allocation.

Fills rooms column by column so that neighbouring columns hold different papers
(or branches), keeps roll numbers in order inside each group, and leaves a column
empty rather than seat two students of the same paper side by side when there is
spare room capacity. Every placement is checked afterwards.
"""
from __future__ import annotations

from collections import OrderedDict, defaultdict

from .common import (clean_rows, iso, issue, issues_text, norm_key, overall_status, s,
                     settings_dict, slot_rank, to_bool, to_date, to_int)


def _roll_key(r):
    t = s(r)
    return (len(t), t)


def generate_seating(payload: dict) -> dict:
    st = settings_dict(payload.get("settings"))
    students = clean_rows(payload.get("students"))
    rooms_in = clean_rows(payload.get("exam_rooms"))
    sessions_in = clean_rows(payload.get("exam_sessions"))
    issues: list[dict] = []
    mix_by = norm_key(st.get("seating_mix_by") or "subject_code")
    if mix_by not in ("subject_code", "branch"):
        mix_by = "subject_code"

    sessions = {}
    for r in sessions_in:
        sid = s(r.get("session_id"))
        if sid:
            sessions[sid] = {"date": to_date(r.get("date")), "slot": s(r.get("slot")).upper() or "FN",
                             "exam": s(r.get("exam_name"))}

    rooms = []
    for r in rooms_in:
        rid = s(r.get("room_id"))
        if not rid or not to_bool(r.get("available"), True):
            continue
        rows_, cols = to_int(r.get("rows"), 0), to_int(r.get("columns"), 0)
        if rows_ <= 0 or cols <= 0:
            issues.append(issue("warning", f"Exam room {rid}: rows/columns missing, skipped."))
            continue
        rooms.append({"id": rid, "rows": rows_, "cols": cols, "block": s(r.get("block"))})
    if not rooms:
        issues.append(issue("error", "No usable rooms in Exam_Rooms (need room_id, rows, columns, available=Yes)."))

    by_session = defaultdict(list)
    for stu in students:
        sid = s(stu.get("session_id"))
        if not sid:
            issues.append(issue("warning", f"Student {s(stu.get('roll_no'))} has no session_id, skipped."))
            continue
        if sid not in sessions:
            issues.append(issue("error", f"Student {s(stu.get('roll_no'))}: session '{sid}' not in Exam_Sessions."))
            continue
        by_session[sid].append(stu)

    # duplicate roll in same session
    for sid, lst in by_session.items():
        seen = set()
        for stu in lst:
            rn = s(stu.get("roll_no"))
            if rn in seen:
                issues.append(issue("error", f"Roll {rn} appears twice in session {sid}."))
            seen.add(rn)

    if any(i["severity"] == "error" for i in issues):
        return _result(issues, [], [], sessions, mix_by)

    seat_rows, summary_rows = [], []
    for sid in sorted(by_session, key=lambda k: (sessions[k]["date"] or to_date("2100-01-01"), slot_rank(sessions[k]["slot"]), k)):
        groups = OrderedDict()
        for stu in sorted(by_session[sid], key=lambda z: (s(z.get(mix_by)), _roll_key(z.get("roll_no")))):
            groups.setdefault(s(stu.get(mix_by)) or "-", []).append(stu)
        queues = {g: list(v) for g, v in groups.items()}
        total = sum(len(v) for v in queues.values())
        capacity = sum(r["rows"] * r["cols"] for r in rooms)
        if total > capacity:
            issues.append(issue("error", f"Session {sid}: {total} students but only {capacity} seats in available rooms."))
            continue

        remaining_capacity = capacity
        for room in rooms:
            if not any(queues.values()):
                break
            prev = None
            room_counts = defaultdict(list)
            for c in range(1, room["cols"] + 1):
                left = sum(len(v) for v in queues.values())
                if left == 0:
                    break
                options = [g for g, v in queues.items() if v and g != prev]
                if not options:
                    # only the same group as the previous column is left
                    spare = remaining_capacity - room["rows"] - left
                    if spare >= 0:
                        prev = None           # leave this column empty
                        remaining_capacity -= room["rows"]
                        continue
                    options = [g for g, v in queues.items() if v]
                    issues.append(issue("warning", f"Session {sid}, room {room['id']}: column {c} seats the same "
                                                    f"{mix_by.replace('_', ' ')} as its neighbour (not enough rooms to avoid it)."))
                g = max(options, key=lambda k: len(queues[k]))
                for rr in range(1, room["rows"] + 1):
                    if not queues[g]:
                        break
                    stu = queues[g].pop(0)
                    seat_rows.append({
                        "session_id": sid, "date": iso(sessions[sid]["date"]), "slot": sessions[sid]["slot"],
                        "room_id": room["id"], "seat": f"R{rr}-C{c}", "row": rr, "column": c,
                        "roll_no": s(stu.get("roll_no")), "name": s(stu.get("name")),
                        "branch": s(stu.get("branch")), "subject_code": s(stu.get("subject_code")),
                    })
                    room_counts[g].append(s(stu.get("roll_no")))
                remaining_capacity -= room["rows"]
                prev = g
            for g, rolls in room_counts.items():
                summary_rows.append({
                    "session_id": sid, "date": iso(sessions[sid]["date"]), "slot": sessions[sid]["slot"],
                    "room_id": room["id"], "group": g, "from_roll": rolls[0], "to_roll": rolls[-1], "count": len(rolls),
                })
        if any(queues.values()):
            issues.append(issue("error", f"Session {sid}: could not seat everyone; add rooms."))

    _verify(seat_rows, mix_by, issues)
    return _result(issues, seat_rows, summary_rows, sessions, mix_by)


def _verify(seat_rows, mix_by, issues):
    """Independent check: no left/right neighbours with the same group."""
    grid = {}
    for r in seat_rows:
        grid[(r["session_id"], r["room_id"], r["row"], r["column"])] = r[mix_by] if mix_by in r else r["subject_code"]
    clashes = 0
    for (sid, room, rr, c), g in grid.items():
        if grid.get((sid, room, rr, c + 1)) == g:
            clashes += 1
    if clashes:
        issues.append(issue("warning", f"Check: {clashes} side-by-side pairs share the same {mix_by.replace('_', ' ')}."))
    else:
        issues.append(issue("info", "Check passed: no two side-by-side students share the same "
                                     f"{mix_by.replace('_', ' ')}."))


def _result(issues, seat_rows, summary_rows, sessions, mix_by):
    status = overall_status(issues)
    if seat_rows:
        head = (f"Seating plan: {len(seat_rows)} students in "
                f"{len({(r['session_id'], r['room_id']) for r in seat_rows})} room-sessions across "
                f"{len({r['session_id'] for r in seat_rows})} sessions, mixed by {mix_by.replace('_', ' ')}.")
    else:
        head = "Seating plan NOT generated: fix the issues below and run again."
    return {
        "module": "seating", "status": status, "issues": issues,
        "stats": {"students": len(seat_rows), "sessions": len({r['session_id'] for r in seat_rows})},
        "summary_text": head + "\n" + issues_text([i for i in issues if i["severity"] != "info"] or issues),
        "seat_rows": seat_rows, "summary_rows": summary_rows,
    }
