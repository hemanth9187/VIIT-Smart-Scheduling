from collections import Counter
import json

def ids(value):
    import re
    return [v.strip() for v in re.split(r'[,;]', str(value or '')) if v.strip()]

def caps(data):
    norms={r['designation'].strip().lower():r for r in data['Workload_Norms']}
    return {r['faculty_id']:min(int(float(v)) for v in [r.get('max_hours_per_week'),norms[r['designation'].strip().lower()].get('max_hours')] if v not in ('',None)) for r in data['Faculty']}

def teaching_errors(data, rows=None):
    limits=caps(data); counts=Counter()
    for r in data['Subjects'] if rows is None else rows:
        for f in ids(r.get('faculty_id') if rows is None else r.get('faculty_ids')):
            counts[f]+=int(float(r['hours_per_week'])) if rows is None else 1
    return [f'{f}: {n} periods exceeds limit {limits[f]}' if f in limits else f'Unknown faculty {f}' for f,n in counts.items() if f not in limits or n>limits[f]]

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
