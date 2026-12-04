"""Module 5 - Workload & Balance Checker.

Counts each faculty member's weekly teaching periods (from the approved timetable)
and exam duties (from the approved roster), compares with the norms for their
designation, and suggests concrete moves from overloaded to underloaded colleagues
in the same department.
"""
from __future__ import annotations

from collections import defaultdict

from .common import clean_rows, issue, issues_text, norm_key, overall_status, s, settings_dict, split_list, to_int


def check_workload(payload: dict) -> dict:
    st = settings_dict(payload.get("settings"))
    faculty = [r for r in clean_rows(payload.get("faculty")) if s(r.get("faculty_id"))]
    tt = clean_rows(payload.get("timetable_long"))
    roster = clean_rows(payload.get("roster"))
    norms_in = clean_rows(payload.get("norms"))
    tol = to_int(st.get("workload_tolerance"), 0)
    issues: list[dict] = []

    norms = {norm_key(s(n.get("designation"))): n for n in norms_in if s(n.get("designation"))}
    if not tt:
        issues.append(issue("warning", "Timetable_Long_Final is empty: teaching load counted as 0. "
                                        "Approve a timetable first."))

    teach = defaultdict(int)
    subj_load = defaultdict(lambda: defaultdict(int))  # fid -> (section, code, type) -> periods
    for r in tt:
        for f in split_list(r.get("faculty_ids")):
            teach[f] += 1
            subj_load[f][(s(r.get("section_id")), s(r.get("subject_code")), s(r.get("type")))] += 1
    duties = defaultdict(int)
    for r in roster:
        duties[s(r.get("faculty_id"))] += 1

    rows = []
    for f in faculty:
        fid = s(f.get("faculty_id"))
        desig = s(f.get("designation"))
        n = norms.get(norm_key(desig), {})
        mn = to_int(n.get("min_hours"), 0)
        caps = [c for c in (to_int(f.get("max_hours_per_week"), None), to_int(n.get("max_hours"), None)) if c]
        mx = min(caps) if caps else 99
        mxd = to_int(n.get("max_duties"), 99)
        if not n:
            issues.append(issue("warning", f"No norm for designation '{desig}' ({fid}); add it to Workload_Norms."))
        t = teach.get(fid, 0)
        d = duties.get(fid, 0)
        if t == 0 and tt:
            stt = "Not in timetable"
        elif t > mx + tol:
            stt = "Overloaded"
        elif t < mn - tol:
            stt = "Underloaded"
        else:
            stt = "OK"
        if d > mxd:
            stt = stt + " / Too many duties" if stt != "OK" else "Too many duties"
        rows.append({
            "faculty_id": fid, "faculty_name": s(f.get("name")), "department": s(f.get("department")),
            "designation": desig, "teaching_periods": t, "min_norm": mn, "max_norm": mx,
            "exam_duties": d, "max_duties": mxd if mxd != 99 else "", "status": stt, "suggestion": "",
        })

    # suggestions: move whole theory subjects from overloaded -> underloaded/spare in same department
    by_id = {r["faculty_id"]: r for r in rows}
    spare = {r["faculty_id"]: r["max_norm"] - r["teaching_periods"] for r in rows}
    for r in sorted(rows, key=lambda z: -(z["teaching_periods"] - z["max_norm"])):
        excess = r["teaching_periods"] - r["max_norm"]
        if excess <= tol:
            continue
        subs = sorted(((k, v) for k, v in subj_load[r["faculty_id"]].items() if k[2].lower() != "lab"),
                      key=lambda kv: kv[1])
        moves = []
        for (sec, code, _), hrs in subs:
            if excess <= 0:
                break
            cands = [c for c in rows if c["department"] == r["department"] and c["faculty_id"] != r["faculty_id"]
                     and spare[c["faculty_id"]] >= hrs]
            if not cands:
                continue
            best = max(cands, key=lambda c: (c["status"] == "Underloaded", spare[c["faculty_id"]]))
            moves.append(f"Move {code} ({sec}, {hrs}h) to {best['faculty_name'] or best['faculty_id']}")
            spare[best["faculty_id"]] -= hrs
            spare[r["faculty_id"]] += hrs
            excess -= hrs
            if by_id[best["faculty_id"]]["suggestion"] == "":
                by_id[best["faculty_id"]]["suggestion"] = f"Can take {code} ({sec}) from {r['faculty_name'] or r['faculty_id']}"
        r["suggestion"] = "; ".join(moves) if moves else "No colleague in the department has spare hours; consider a guest/adjunct."
    for r in rows:
        if r["status"].startswith("Underloaded") and not r["suggestion"]:
            r["suggestion"] = "Has spare hours: can take an elective, lab batch or remedial classes."

    over = [r for r in rows if r["status"].startswith("Overloaded")]
    under = [r for r in rows if r["status"].startswith("Underloaded")]
    dut = [r for r in rows if "duties" in r["status"]]
    for r in over:
        issues.append(issue("warning", f"{r['faculty_name']} ({r['department']}) teaches {r['teaching_periods']} "
                                        f"periods/week, above the max of {r['max_norm']}."))
    for r in dut:
        issues.append(issue("warning", f"{r['faculty_name']} has {r['exam_duties']} exam duties, above {r['max_duties']}."))

    dept = defaultdict(lambda: {"faculty": 0, "periods": 0})
    for r in rows:
        dept[r["department"]]["faculty"] += 1
        dept[r["department"]]["periods"] += r["teaching_periods"]
    stats = {"faculty": len(rows), "overloaded": len(over), "underloaded": len(under), "duty_overloaded": len(dut),
             "departments": {k: {**v, "avg_periods": round(v["periods"] / v["faculty"], 1)} for k, v in dept.items()}}
    status = overall_status(issues)
    head = (f"Workload check for {len(rows)} faculty: {len(over)} overloaded, {len(under)} underloaded, "
            f"{len(dut)} with too many exam duties.")
    return {"module": "workload", "status": status, "stats": stats, "issues": issues,
            "summary_text": head + "\n" + issues_text(issues), "workload_rows": rows}
