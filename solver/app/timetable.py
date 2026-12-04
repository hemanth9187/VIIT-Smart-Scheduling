"""Module 2 - Automatic Timetable Generator (Google OR-Tools CP-SAT).

Hard rules
  * every subject gets exactly its weekly hours
  * a section, a faculty member, or a room is never in two places at once
  * labs run as one continuous block (2 or 3 periods) and never cross lunch
  * at most one lab block of the same subject per day; theory spread across the week
  * faculty unavailable slots respected, max periods/day and max consecutive periods
Soft goals
  * keep the last period of the day light
  * avoid a faculty member's day being heavily lopsided
"""
from __future__ import annotations

import math
from collections import defaultdict

from ortools.sat.python import cp_model

from .common import (clean_rows, issue, issues_text, overall_status, s, settings_dict,
                     split_list, to_int)


class Config:
    def __init__(self, st: dict):
        self.days = [d.strip().upper()[:3] for d in (st.get("days") or "MON,TUE,WED,THU,FRI,SAT").split(",") if d.strip()]
        self.P = to_int(st.get("periods_per_day"), 7)
        self.lunch_after = to_int(st.get("lunch_after_period"), 4)
        self.max_per_day = to_int(st.get("max_periods_per_day_faculty"), 5)
        self.max_consec = to_int(st.get("max_consecutive_periods_faculty"), 3)
        self.lab_block = to_int(st.get("lab_block_default"), 3)
        self.time_limit = to_int(st.get("solver_time_limit_sec"), 30)


def _parse_unavailable(v, days, P):
    """'MON-1; FRI-7; SAT' -> set of (day, period). A bare day blocks the whole day."""
    out = set()
    for tok in split_list(v):
        parts = tok.upper().replace(" ", "").split("-")
        d = parts[0][:3]
        if d not in days:
            continue
        if len(parts) == 1:
            out.update((d, p) for p in range(1, P + 1))
        else:
            for p in parts[1:]:
                pi = to_int(p)
                if pi and 1 <= pi <= P:
                    out.add((d, pi))
    return out


def generate_timetable(payload: dict) -> dict:
    cfg = Config(settings_dict(payload.get("settings")))
    sections = {s(r.get("section_id")): r for r in clean_rows(payload.get("sections")) if s(r.get("section_id"))}
    faculty = {s(r.get("faculty_id")): r for r in clean_rows(payload.get("faculty")) if s(r.get("faculty_id"))}
    rooms = {s(r.get("room_id")): r for r in clean_rows(payload.get("rooms")) if s(r.get("room_id"))}
    subj_rows = clean_rows(payload.get("subjects"))
    issues: list[dict] = []

    D, P, L = cfg.days, cfg.P, cfg.lunch_after
    slots = [(d, p) for d in D for p in range(1, P + 1)]
    lab_rooms = [rid for rid, r in rooms.items() if "lab" in s(r.get("type")).lower()]

    # ---------- parse assignments ----------
    A = []
    for i, r in enumerate(subj_rows):
        sec, code = s(r.get("section_id")), s(r.get("subject_code"))
        fids = split_list(r.get("faculty_id"))
        hrs = to_int(r.get("hours_per_week"), 0)
        is_lab = any(w in s(r.get("type")).lower() for w in ("lab", "practical"))
        tag = f"{sec} {code}"
        if sec not in sections:
            issues.append(issue("error", f"Subjects row {i + 2}: section '{sec}' is not in the Sections tab."))
            continue
        if not fids:
            issues.append(issue("error", f"{tag}: no faculty_id given."))
            continue
        bad = [f for f in fids if f not in faculty]
        if bad:
            issues.append(issue("error", f"{tag}: faculty {', '.join(bad)} not found in the Faculty tab."))
            continue
        if hrs <= 0:
            issues.append(issue("warning", f"{tag}: hours_per_week is 0 or blank, skipped."))
            continue
        block = to_int(r.get("lab_block"), cfg.lab_block) if is_lab else 1
        if is_lab and hrs % block != 0:
            issues.append(issue("error", f"{tag}: lab hours ({hrs}) are not a multiple of the lab block ({block})."))
            continue
        room = s(r.get("room"))
        if room and room not in rooms:
            issues.append(issue("warning", f"{tag}: room '{room}' not in Rooms tab; room check ignored for it."))
            room = ""
        if is_lab:
            cand_rooms = [room] if room else lab_rooms
            if not cand_rooms:
                issues.append(issue("warning", f"{tag}: no Lab rooms in the Rooms tab; lab room not allocated."))
        else:
            home = s(sections[sec].get("home_room"))
            room = room or (home if home in rooms else "")
            cand_rooms = [room] if room else []
        A.append({
            "idx": len(A), "section": sec, "code": code, "name": s(r.get("subject_name")) or code,
            "faculty": fids, "hours": hrs, "lab": is_lab, "block": block, "rooms": cand_rooms,
        })

    # ---------- pre-checks (plain-language, before the solver) ----------
    by_sec = defaultdict(list)
    by_fac = defaultdict(list)
    for a in A:
        by_sec[a["section"]].append(a)
        for f in a["faculty"]:
            by_fac[f].append(a)

    for sec, lst in by_sec.items():
        tot = sum(a["hours"] for a in lst)
        if tot > len(slots):
            issues.append(issue("error", f"Section {sec} needs {tot} periods/week but only {len(slots)} slots exist."))
        strength = to_int(sections[sec].get("strength"), 0)
        home = s(sections[sec].get("home_room"))
        if home in rooms and strength and to_int(rooms[home].get("capacity"), 999) < strength:
            issues.append(issue("warning", f"Section {sec} has {strength} students but home room {home} "
                                            f"seats {rooms[home].get('capacity')}."))

    unavail = {}
    for fid, fr in faculty.items():
        unavail[fid] = _parse_unavailable(fr.get("unavailable_slots"), D, P)
    for fid, lst in by_fac.items():
        tot = sum(a["hours"] for a in lst)
        cap = to_int(faculty[fid].get("max_hours_per_week"), None)
        free = len(slots) - len(unavail[fid])
        name = s(faculty[fid].get("name")) or fid
        if cap is not None and tot > cap:
            issues.append(issue("warning", f"{name} ({fid}) is allotted {tot} periods/week, above their max of {cap}."))
        if tot > free:
            issues.append(issue("error", f"{name} ({fid}) needs {tot} periods but is available for only {free}."))
        day_cap = sum(min(cfg.max_per_day, sum(1 for p in range(1, P + 1) if (d, p) not in unavail[fid]))
                      for d in D)
        if tot > day_cap:
            issues.append(issue("error", f"{name} ({fid}) needs {tot} periods but, with their unavailable slots and "
                                          f"the {cfg.max_per_day}-periods-a-day cap, can teach at most {day_cap}."))

    lab_demand = sum(a["hours"] for a in A if a["lab"] and len(a["rooms"]) > 0 and a["rooms"] == lab_rooms)
    if lab_rooms and lab_demand > len(lab_rooms) * len(slots):
        issues.append(issue("error", f"Lab demand ({lab_demand} periods) exceeds total lab room capacity."))

    if any(i["severity"] == "error" for i in issues):
        return _result(issues, cfg, [], [], "NOT_RUN", sections, faculty)

    # ---------- solve ----------
    status, sol = _solve(A, cfg, unavail, slots, relax=set())
    if status in ("OPTIMAL", "FEASIBLE"):
        return _result(issues, cfg, A, sol, status, sections, faculty)

    if status == "UNKNOWN":
        issues.append(issue("error", f"No timetable found within {cfg.time_limit}s. Increase solver_time_limit_sec "
                                      f"in Settings or loosen rules."))
        return _result(issues, cfg, [], [], status, sections, faculty)

    # Infeasible: find which rule group is responsible by relaxing one at a time.
    explanations = {
        "unavailability": "faculty unavailable slots (Faculty.unavailable_slots)",
        "daily_caps": "the per-day and consecutive-period limits for faculty",
        "rooms": "room clashes (shared home rooms / not enough lab rooms)",
        "spread": "the 'theory spread across days / one lab block per day' rule",
    }
    culprits = []
    for key in explanations:
        st2, _ = _solve(A, cfg, unavail, slots, relax={key}, time_limit=max(5, cfg.time_limit // 3))
        if st2 in ("OPTIMAL", "FEASIBLE"):
            culprits.append(explanations[key])
    if culprits:
        issues.append(issue("error", "No valid timetable with the current rules. It becomes possible if you relax "
                                      "any ONE of: " + "; ".join(culprits) + "."))
    else:
        issues.append(issue("error", "No valid timetable even after relaxing single rule groups. Check overall load: "
                                      "too many periods for the faculty/rooms available."))
    return _result(issues, cfg, [], [], "INFEASIBLE", sections, faculty)


def _solve(A, cfg, unavail, slots, relax: set, time_limit=None):
    D, P, L = cfg.days, cfg.P, cfg.lunch_after
    m = cp_model.CpModel()
    occ = {}            # (a, d, p) -> linear expr
    room_use = defaultdict(list)   # (room, d, p) -> [bool vars]
    theory_vars = {}
    lab_vars = {}

    def valid_starts(b):
        out = []
        for p in range(1, P - b + 2):
            end = p + b - 1
            if L and p <= L < end:
                continue
            out.append(p)
        return out

    for a in A:
        i = a["idx"]
        if not a["lab"]:
            for d in D:
                for p in range(1, P + 1):
                    v = m.NewBoolVar(f"t{i}_{d}_{p}")
                    theory_vars[(i, d, p)] = v
                    occ[(i, d, p)] = v
                    if a["rooms"]:
                        room_use[(a["rooms"][0], d, p)].append(v)
            m.Add(sum(theory_vars[(i, d, p)] for d in D for p in range(1, P + 1)) == a["hours"])
            if "spread" not in relax:
                per_day = math.ceil(a["hours"] / len(D))
                for d in D:
                    m.Add(sum(theory_vars[(i, d, p)] for p in range(1, P + 1)) <= per_day)
        else:
            b = a["block"]
            starts = valid_starts(b)
            rlist = a["rooms"] if (a["rooms"] and "rooms" not in relax) else [None]
            cover = defaultdict(list)
            day_starts = defaultdict(list)
            all_starts = []
            for d in D:
                for p0 in starts:
                    for r in rlist:
                        v = m.NewBoolVar(f"l{i}_{d}_{p0}_{r}")
                        lab_vars[(i, d, p0, r)] = v
                        all_starts.append(v)
                        day_starts[d].append(v)
                        for p in range(p0, p0 + b):
                            cover[(d, p)].append(v)
                            if r is not None:
                                room_use[(r, d, p)].append(v)
            m.Add(sum(all_starts) == a["hours"] // b)
            if "spread" not in relax:
                for d in D:
                    m.Add(sum(day_starts[d]) <= 1)
            for d in D:
                for p in range(1, P + 1):
                    occ[(i, d, p)] = sum(cover[(d, p)]) if cover[(d, p)] else 0

    by_sec = defaultdict(list)
    by_fac = defaultdict(list)
    for a in A:
        by_sec[a["section"]].append(a["idx"])
        for f in a["faculty"]:
            by_fac[f].append(a["idx"])

    for sec, idxs in by_sec.items():
        for d, p in slots:
            m.Add(sum(occ[(i, d, p)] for i in idxs) <= 1)

    for f, idxs in by_fac.items():
        for d, p in slots:
            expr = sum(occ[(i, d, p)] for i in idxs)
            if "unavailability" not in relax and (d, p) in unavail.get(f, set()):
                m.Add(expr == 0)
            else:
                m.Add(expr <= 1)
        if "daily_caps" not in relax:
            for d in D:
                m.Add(sum(occ[(i, d, p)] for i in idxs for p in range(1, P + 1)) <= cfg.max_per_day)
                # consecutive limit, windows that don't cross lunch
                w = cfg.max_consec + 1
                for p0 in range(1, P - w + 2):
                    if L and p0 <= L < p0 + w - 1:
                        continue
                    m.Add(sum(occ[(i, d, p)] for i in idxs for p in range(p0, p0 + w)) <= cfg.max_consec)

    if "rooms" not in relax:
        for key, vs in room_use.items():
            if len(vs) > 1:
                m.Add(sum(vs) <= 1)

    # soft: keep last period light
    last = [occ[(a["idx"], d, P)] for a in A for d in D]
    m.Minimize(sum(last))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = float(time_limit or cfg.time_limit)
    solver.parameters.num_search_workers = 8
    st = solver.Solve(m)
    name = solver.StatusName(st)
    if st not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return name, None

    sol = []
    for (i, d, p), v in theory_vars.items():
        if solver.Value(v):
            sol.append((i, d, p, A[i]["rooms"][0] if A[i]["rooms"] else ""))
    for (i, d, p0, r), v in lab_vars.items():
        if solver.Value(v):
            for p in range(p0, p0 + A[i]["block"]):
                sol.append((i, d, p, r or ""))
    return name, sol


def _result(issues, cfg, A, sol, solver_status, sections, faculty):
    long_rows, grid_rows = [], []
    if sol:
        fac_name = {fid: s(fr.get("name")) or fid for fid, fr in faculty.items()}
        cell = {}
        for i, d, p, room in sol:
            a = A[i]
            long_rows.append({
                "section_id": a["section"], "day": d, "period": p, "subject_code": a["code"],
                "subject_name": a["name"], "type": "Lab" if a["lab"] else "Theory",
                "faculty_ids": ", ".join(a["faculty"]),
                "faculty_names": ", ".join(fac_name[f] for f in a["faculty"]), "room": room,
            })
            label = a["code"] + (" LAB" if a["lab"] else "") + f" ({', '.join(a['faculty'])})"
            if a["lab"] and room:
                label += f" @ {room}"
            cell[(a["section"], d, p)] = label
        day_order = {d: k for k, d in enumerate(cfg.days)}
        long_rows.sort(key=lambda r: (r["section_id"], day_order[r["day"]], r["period"]))
        for sec in sorted({a["section"] for a in A}):
            for d in cfg.days:
                row = {"section_id": sec, "day": d}
                for p in range(1, cfg.P + 1):
                    row[f"P{p}"] = cell.get((sec, d, p), "")
                grid_rows.append(row)

    infeasible = solver_status in ("INFEASIBLE", "UNKNOWN")
    status = overall_status(issues, infeasible)
    if sol:
        head = (f"Timetable generated for {len({a['section'] for a in A})} sections, "
                f"{len({f for a in A for f in a['faculty']})} faculty, {len(long_rows)} periods placed "
                f"(solver: {solver_status}).")
    elif solver_status == "NOT_RUN":
        head = "Timetable NOT generated: fix the input errors below and run again."
    else:
        head = f"Timetable NOT generated (solver: {solver_status})."
    return {
        "module": "timetable", "status": status, "solver_status": solver_status,
        "stats": {"sections": len({a['section'] for a in A}) if sol else 0, "periods_placed": len(long_rows),
                  "days": cfg.days, "periods_per_day": cfg.P, "lunch_after_period": cfg.lunch_after},
        "issues": issues, "summary_text": head + "\n" + issues_text(issues),
        "timetable_long": long_rows, "timetable_grid": grid_rows,
    }
