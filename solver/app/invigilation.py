"""Module 3 - Duty & Invigilation Roster (Google OR-Tools CP-SAT).

Hard rules
  * each exam session gets exactly (rooms x invigilators_per_room + reserves) staff
  * nobody on leave is assigned; only exam_duty_eligible faculty are used
  * at most max_duties_per_day per person per day, and max_duties_per_faculty overall
Fairness (objective)
  * duties shared in proportion to each person's duty_weight (e.g. Professors 0.5,
    Assistant Professors 1.0), minimising the biggest deviation from a fair share.
"""
from __future__ import annotations

from collections import defaultdict

from ortools.sat.python import cp_model

from .common import (clean_rows, iso, issue, issues_text, overall_status, s, settings_dict, slot_rank,
                     to_bool, to_date, to_float, to_int)

SLOTS = ("FN", "AN")


def _slot(v):
    t = s(v).upper()
    if t.startswith("A") or "PM" in t or "AFTER" in t:
        return "AN"
    return "FN"


def generate_roster(payload: dict) -> dict:
    st = settings_dict(payload.get("settings"))
    faculty = [r for r in clean_rows(payload.get("faculty")) if s(r.get("faculty_id"))]
    sessions_in = clean_rows(payload.get("exam_sessions"))
    leave = clean_rows(payload.get("leave"))
    seat_summary = clean_rows(payload.get("seating_summary"))
    issues: list[dict] = []

    per_room = to_int(st.get("invigilators_per_room"), 1)
    reserves = to_int(st.get("reserve_invigilators_per_session"), 1)
    max_total = to_int(st.get("max_duties_per_faculty"), 99)
    max_day = to_int(st.get("max_duties_per_day"), 1)
    time_limit = to_int(st.get("solver_time_limit_sec"), 30)

    # rooms used per session from an approved seating plan, if provided
    rooms_from_seating = defaultdict(list)
    for r in seat_summary:
        sid, room = s(r.get("session_id")), s(r.get("room_id"))
        if sid and room and room not in rooms_from_seating[sid]:
            rooms_from_seating[sid].append(room)

    sessions = []
    for r in sessions_in:
        sid = s(r.get("session_id"))
        d = to_date(r.get("date"))
        if not sid or not d:
            issues.append(issue("error", f"Exam session '{sid or '?'}' has a missing id or unreadable date."))
            continue
        rooms = rooms_from_seating.get(sid, [])
        n_rooms = to_int(r.get("rooms_needed"), None)
        if n_rooms is None:
            n_rooms = len(rooms)
        if not n_rooms:
            issues.append(issue("error", f"Session {sid}: rooms_needed is blank and no seating plan found for it."))
            continue
        # Seating coverage validation
        if not rooms:
            issues.append(issue(
                "warning",
                f"Session {sid}: No published seating allocation. "
                f"Using manual requirement of {n_rooms} rooms. "
                "Room assignments are provisional."
            ))
        elif len(rooms) != n_rooms:
            issues.append(issue(
                "warning",
                f"Session {sid}: Published seating has {len(rooms)} rooms "
                f"but configured requirement is {n_rooms}. "
                "Verify room assignments before publication."
            ))

        if rooms:
            n_rooms = len(rooms)
        room_labels = rooms if rooms else [f"Room {k + 1}" for k in range(n_rooms)]
        sessions.append({"id": sid, "date": d, "slot": _slot(r.get("slot")), "exam": s(r.get("exam_name")),
                         "rooms": room_labels[:n_rooms], "need": n_rooms * per_room + reserves})

    eligible = [f for f in faculty if to_bool(f.get("exam_duty_eligible"), True)]
    fids = [s(f.get("faculty_id")) for f in eligible]
    finfo = {s(f.get("faculty_id")): f for f in eligible}
    weight = {fid: max(0.1, to_float(finfo[fid].get("duty_weight"), 1.0)) for fid in fids}

    # leave -> set of (date, slot)
    on_leave = defaultdict(set)
    for lv in leave:
        fid = s(lv.get("faculty_id"))
        a = to_date(lv.get("from_date") or lv.get("date"))
        b = to_date(lv.get("to_date")) or a
        if not fid or not a:
            continue
        sl = s(lv.get("slot")).upper()
        slots = SLOTS if sl in ("", "BOTH", "FULL", "FULL DAY") else (_slot(sl),)
        for ses in sessions:
            if a <= ses["date"] <= b and ses["slot"] in slots:
                on_leave[fid].add(ses["id"])

    # pre-checks
    for ses in sessions:
        avail = [f for f in fids if ses["id"] not in on_leave[f]]
        if len(avail) < ses["need"]:
            issues.append(issue("error", f"Session {ses['id']} ({iso(ses['date'])} {ses['slot']}) needs {ses['need']} "
                                          f"invigilators but only {len(avail)} eligible staff are free."))
    day_need = defaultdict(int)
    day_ids = defaultdict(list)
    for ses in sessions:
        day_need[ses["date"]] += ses["need"]
        day_ids[ses["date"]].append(ses["id"])
    for dte, need in sorted(day_need.items()):
        cap = sum(min(max_day, sum(1 for sid in day_ids[dte] if sid not in on_leave[f])) for f in fids)
        if need > cap:
            issues.append(issue("error", f"{iso(dte)} needs {need} duties across its sessions, but with "
                                          f"max_duties_per_day={max_day} the free staff can cover only {cap}. "
                                          f"Add eligible staff, reduce reserves, or allow 2 duties a day."))
    total_need = sum(x["need"] for x in sessions)
    if fids and total_need > len(fids) * max_total:
        issues.append(issue("error", f"Total duties needed ({total_need}) exceed what {len(fids)} staff can do "
                                      f"at max {max_total} each. Raise max_duties_per_faculty or add staff."))
    if not sessions or not fids:
        issues.append(issue("error", "Need at least one exam session and one eligible faculty member."))
    if any(i["severity"] == "error" for i in issues):
        return _result(issues, [], [], "NOT_RUN", sessions)

    # model
    m = cp_model.CpModel()
    x = {}
    for f in fids:
        for ses in sessions:
            if ses["id"] not in on_leave[f]:
                x[(f, ses["id"])] = m.NewBoolVar(f"x_{f}_{ses['id']}")
    for ses in sessions:
        m.Add(sum(x[(f, ses["id"])] for f in fids if (f, ses["id"]) in x) == ses["need"])
    by_day = defaultdict(list)
    for ses in sessions:
        by_day[ses["date"]].append(ses["id"])
    load = {}
    for f in fids:
        mine = [x[(f, sid)] for sid in (ses["id"] for ses in sessions) if (f, sid) in x]
        load[f] = sum(mine) if mine else 0
        if mine:
            m.Add(sum(mine) <= max_total)
        for dte, sids in by_day.items():
            vs = [x[(f, sid)] for sid in sids if (f, sid) in x]
            if len(vs) > max_day:
                m.Add(sum(vs) <= max_day)

    # fairness: fair share proportional to weight, scaled x100
    wsum = sum(weight.values())
    target = {f: total_need * weight[f] / wsum for f in fids}
    devs = []
    max_dev = m.NewIntVar(0, 100 * total_need, "max_dev")
    for f in fids:
        dv = m.NewIntVar(0, 100 * total_need, f"dev_{f}")
        t100 = int(round(target[f] * 100))
        m.Add(dv >= 100 * load[f] - t100)
        m.Add(dv >= t100 - 100 * load[f])
        m.Add(max_dev >= dv)
        devs.append(dv)
    # also avoid duties on consecutive days for the same person (soft)
    days_sorted = sorted(by_day)
    consec_pen = []
    for f in fids:
        for d1, d2 in zip(days_sorted, days_sorted[1:]):
            if (d2 - d1).days == 1:
                a = [x[(f, sid)] for sid in by_day[d1] if (f, sid) in x]
                b = [x[(f, sid)] for sid in by_day[d2] if (f, sid) in x]
                if a and b:
                    ua, ub = m.NewBoolVar(f"ua_{f}_{d1}"), m.NewBoolVar(f"ub_{f}_{d2}")
                    m.Add(sum(a) <= len(a) * ua)
                    m.Add(sum(b) <= len(b) * ub)
                    both = m.NewBoolVar(f"c_{f}_{d1}")
                    m.Add(both >= ua + ub - 1)
                    consec_pen.append(both)
    m.Minimize(1000 * max_dev + 10 * sum(devs) + 5 * sum(consec_pen))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(time_limit)
    solver.parameters.num_search_workers = 8
    status = solver.Solve(m)
    sname = solver.StatusName(status)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        msg = ("No fair roster exists with these rules (check leave clashes and max_duties_per_day)."
               if status == cp_model.INFEASIBLE else f"No roster found within {time_limit}s; raise solver_time_limit_sec.")
        issues.append(issue("error", msg))
        return _result(issues, [], [], sname, sessions)

    # build output; spread departments across rooms
    rows = []
    counts = defaultdict(int)
    for ses in sorted(sessions, key=lambda z: (z["date"], slot_rank(z["slot"]))):
        chosen = [f for f in fids if (f, ses["id"]) in x and solver.Value(x[(f, ses["id"])])]
        chosen.sort(key=lambda f: (s(finfo[f].get("department")), f))
        n_room = len(ses["rooms"]) * per_room
        for k, f in enumerate(chosen):
            counts[f] += 1
            role = "Invigilator" if k < n_room else "Reserve"
            room = ses["rooms"][k // per_room] if k < n_room else ""
            rows.append({
                "session_id": ses["id"], "date": iso(ses["date"]), "slot": ses["slot"], "exam_name": ses["exam"],
                "faculty_id": f, "faculty_name": s(finfo[f].get("name")), "email": s(finfo[f].get("email")),
                "department": s(finfo[f].get("department")), "role": role, "room": room,
            })
    load_rows = [{
        "faculty_id": f, "faculty_name": s(finfo[f].get("name")), "designation": s(finfo[f].get("designation")),
        "duty_weight": weight[f], "duties": counts[f], "fair_share": round(target[f], 1),
    } for f in fids]
    spread = [r["duties"] for r in load_rows]
    issues.append(issue("info", f"Duties per person range from {min(spread)} to {max(spread)}."))
    return _result(issues, rows, load_rows, sname, sessions)


def _result(issues, rows, load_rows, sname, sessions):
    infeasible = sname in ("INFEASIBLE", "UNKNOWN", "MODEL_INVALID")
    status = overall_status(issues, infeasible)
    if rows:
        head = (f"Invigilation roster for {len(sessions)} sessions, {len(rows)} duties allotted to "
                f"{len({r['faculty_id'] for r in rows})} staff (solver: {sname}).")
    else:
        head = "Roster NOT generated: fix the issues below and run again."
    return {
        "module": "roster", "status": status, "solver_status": sname, "issues": issues,
        "stats": {"sessions": len(sessions), "duties": len(rows)},
        "summary_text": head + "\n" + issues_text([i for i in issues if i["severity"] != "info"] or issues),
        "roster_rows": rows, "load_rows": load_rows,
    }
