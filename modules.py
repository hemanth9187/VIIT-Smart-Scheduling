from datasets import load_data
from storage import Store, ROOT
from solver.app.calendar_check import check_calendar
from solver.app.timetable import generate_timetable
from solver.app.invigilation import generate_roster
from solver.app.seating import generate_seating
from solver.app.workload import check_workload
from solver.app.pdfs import seating_pdf

def run(module,store=None,data=None):
    store=store or Store(); d=data if data is not None else load_data()
    p={'settings':d['Settings']}
    mapping={
      'calendar':(check_calendar,{'phases':'Academic_Phases','holidays':'Holidays','events':'Events'},'calendar_rows'),
      'timetable':(generate_timetable,{'sections':'Sections','faculty':'Faculty','subjects':'Subjects','rooms':'Rooms'},'timetable_long'),
      'seating':(generate_seating,{'students':'Exam_Students','exam_rooms':'Exam_Rooms','exam_sessions':'Exam_Sessions'},'seat_rows'),
      'roster':(generate_roster,{'faculty':'Faculty','exam_sessions':'Exam_Sessions','leave':'Leave'},'roster_rows'),
      'workload':(check_workload,{'faculty':'Faculty','norms':'Workload_Norms'},'workload_rows')}
    fn,keys,output=mapping[module]; p.update({k:d[v] for k,v in keys.items()})
    if module=='roster':
        seats=store.final('seating').get('summary_rows',[])
        if not seats: return {'error':'Publish an approved seating plan first.'}
        p.update(seating_summary=seats,seating_source='final')
    if module=='workload':
        p.update(timetable_long=store.final('timetable').get('timetable_long',[]),roster=store.final('roster').get('roster_rows',[]))
        if not p['timetable_long']: return {'error':'Publish an approved timetable first.'}
    from validation import teaching_errors, seating_errors
    if module=='timetable':
        errors=teaching_errors(d)
        if errors: return {'error': '; '.join(errors)}
    if module=='roster':
        errors=seating_errors(d,store.final('seating'))
        if errors: return {'error': '; '.join(errors)}
    result=fn(p)
    if module=='seating':
        errors=seating_errors(d,result)
        if errors: return {'error': '; '.join(errors)}
    response={k:result[k] for k in ('status','stats','issues','summary_text')}
    if result.get(output) and not any(i.get('severity')=='error' for i in result['issues']) and result['status'] not in ('ERROR','INFEASIBLE'):
        ident=store.save(module,result); response['draft_id']=ident
        response['approval']='Pending'
    else: response['approval']='Not eligible for approval'
    return response

def pdf_for(ident,store=None):
    d=(store or Store()).get(ident)
    if d['module']!='seating': raise ValueError('Not a seating draft')
    return seating_pdf(d['payload'])
