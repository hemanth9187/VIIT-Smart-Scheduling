from collections import Counter
import json

def ids(value):
    import re
    return [v.strip() for v in re.split(r'[,;]', str(value or '')) if v.strip()]

def _number(value):
    """Return an int for a numeric cell, or None when blank / not a number."""
    if value is None or str(value).strip() == '':
        return None
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return None

def _caps_with_problems(data):
    norms = {}
    for r in data.get('Workload_Norms', []) or []:
        key = str(r.get('designation') or '').strip().lower()
        if key:
            norms[key] = r
    limits, problems = {}, []
    for r in data.get('Faculty', []) or []:
        fid = str(r.get('faculty_id') or '').strip()
        if not fid:
            problems.append('A Faculty row has no faculty_id.')
            continue
        designation = str(r.get('designation') or '').strip()
        norm = norms.get(designation.lower())
        values = [v for v in (_number(r.get('max_hours_per_week')),
                              _number(norm.get('max_hours')) if norm else None) if v is not None]
        if values:
            limits[fid] = min(values)
        elif not designation:
            problems.append(f'{fid}: designation is blank and no max_hours_per_week is set.')
        elif norm is None:
            problems.append(f'{fid}: designation "{designation}" is not listed in Workload_Norms.')
        else:
            problems.append(f'{fid}: no valid hour limit for designation "{designation}".')
    return limits, problems

def caps(data):
    return _caps_with_problems(data)[0]

def teaching_errors(data, rows=None):
    limits, errors = _caps_with_problems(data)
    known = {str(r.get('faculty_id') or '').strip() for r in data.get('Faculty', []) or []}
    counts = Counter()
    for r in (data.get('Subjects', []) or []) if rows is None else rows:
        if rows is None:
            hours = _number(r.get('hours_per_week'))
            if hours is None:
                code = r.get('subject_code') or r.get('subject_id') or 'A subject'
                errors.append(f'{code}: hours_per_week is blank or not a number.')
                continue
        else:
            hours = 1
        for f in ids(r.get('faculty_id') if rows is None else r.get('faculty_ids')):
            counts[f] += hours
    for f, n in counts.items():
        if f not in known:
            errors.append(f'Unknown faculty {f}')
        elif f in limits and n > limits[f]:
            errors.append(f'{f}: {n} periods exceeds limit {limits[f]}')
    return errors

def seating_errors(data, payload):
    expected=Counter((str(r['session_id']),str(r['roll_no']),str(r['subject_code'])) for r in data['Exam_Students'])
    actual=Counter((str(r['session_id']),str(r['roll_no']),str(r['subject_code'])) for r in payload.get('seat_rows',[]))
    sessions={str(r['session_id']) for r in data['Exam_Sessions']}
    missing=sessions-{k[0] for k in expected}
    errors=['Missing exam registrations: '+', '.join(sorted(missing))] if missing else []
    if expected!=actual: errors.append('Seating does not match current exam registrations; regenerate seating.')
    if any(n>1 for n in expected.values()): errors.append('Duplicate exam registrations.')
    if {k[0] for k in expected}-sessions: errors.append('Unknown exam session in registrations.')
    return errors

def publication_errors(module,payload,data,conn):
    def final(m):
        r=conn.execute('SELECT d.payload FROM finals f JOIN drafts d ON d.id=f.draft_id WHERE f.module=?',(m,)).fetchone()
        return json.loads(r[0]) if r else {}
    if module=='timetable': return teaching_errors(data,payload.get('timetable_long',[]))
    if module=='seating': return seating_errors(data,payload)
    if module=='workload':
        return ['Workload exceeds permitted limits; correct timetable and regenerate.'] if any(r.get('status','').startswith('Overloaded') or 'Too many duties' in r.get('status','') for r in payload.get('workload_rows',[])) else teaching_errors(data,final('timetable').get('timetable_long',[]))
    if module=='roster':
        seat=final('seating'); errors=seating_errors(data,seat)
        rooms={(r['session_id'],r['room_id']) for r in seat.get('summary_rows',[])}
        assigned={(r['session_id'],r['room']) for r in payload.get('roster_rows',[]) if r.get('role')=='Invigilator'}
        if rooms!=assigned: errors.append('Roster rooms do not match published seating; regenerate roster.')
        return errors
    return []
