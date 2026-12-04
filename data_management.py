import json, io, sqlite3, os
from pathlib import Path
from auth import connect
from datasets import INPUTS, load_data
from validation import teaching_errors

def render(user, selected_dataset=None, embedded=False):
    import streamlit as st
    import pandas as pd
    from openpyxl import Workbook
    with connect() as c:
        account=c.execute('SELECT role FROM users WHERE id=? AND active=1',(user['id'],)).fetchone()
    if not account or account['role']!='admin':
        st.error('Administrator access required'); return
    if not embedded:
        st.title('Academic Data Management')
    if os.getenv('GOOGLE_SHEET_ID'):
        st.warning('Google Sheets is active; local editing disabled.'); return
    data=load_data()
    name=selected_dataset or st.selectbox('Dataset',INPUTS)
    original=data[name]
    columns=list(original[0]) if original else []
    if not columns:
        st.error('No column schema available.'); return
    wb=Workbook(); ws=wb.active; ws.title=name; ws.append(columns)
    for row in original: ws.append([row.get(k,'') for k in columns])
    out=io.BytesIO(); wb.save(out)
    st.download_button('Download Excel',out.getvalue(),name+'.xlsx')
    upload=st.file_uploader('Import replacement Excel dataset',type=['xlsx'],key=name)
    frame=pd.DataFrame(original,columns=columns).fillna('').astype(str)
    if upload:
        try:
            frame=pd.read_excel(upload,dtype=str,keep_default_na=False)
            if list(frame.columns)!=columns: raise ValueError('Excel headers must match the downloaded template exactly.')
        except Exception as e: st.error(str(e)); return
    edited=st.data_editor(frame,num_rows='dynamic',key='edit_'+name)
    rows=edited.fillna('').astype(str).to_dict('records')
    keys={'Faculty':['faculty_id'],'Sections':['section_id'],'Subjects':['section_id','subject_code'],'Rooms':['room_id'],'Exam_Sessions':['session_id'],'Exam_Students':['session_id','roll_no'],'Exam_Rooms':['room_id'],'Settings':['key'],'Workload_Norms':['designation']}.get(name,[])
    errors=[]
    if keys:
        values=[tuple(r[k].strip() for k in keys) for r in rows]
        if any(not all(v) for v in values) or len(set(values))!=len(values): errors.append('Blank or duplicate record identifiers.')
    candidate={**data,name:rows}
    from validation import ids
    faculty={r['faculty_id'] for r in candidate['Faculty']}; sections={r['section_id'] for r in candidate['Sections']}; sessions={r['session_id'] for r in candidate['Exam_Sessions']}
    if any(not ids(r['faculty_id']) or not set(ids(r['faculty_id']))<=faculty or r['section_id'] not in sections for r in candidate['Subjects']): errors.append('Invalid faculty or section reference in Subjects.')
    if any(r['session_id'] not in sessions or r['section_id'] not in sections for r in candidate['Exam_Students']): errors.append('Invalid exam session or section reference.')
    if any(r['faculty_id'] not in faculty for r in candidate['Leave']): errors.append('Invalid faculty reference in Leave.')
    try:
        for warning in teaching_errors(candidate): st.warning(warning)
    except Exception as e: errors.append('Invalid workload configuration: '+str(e))
    for error in errors: st.error(error)
    st.caption('Changes affect future drafts only. Existing published snapshots remain unchanged. Verify subject expertise and real exam data before saving.')
    confirm=st.checkbox('I confirm these replacement records are correct')
    if st.button('Save dataset',disabled=bool(errors) or not confirm):
        with connect() as c:
            c.execute('BEGIN IMMEDIATE')
            c.execute('CREATE TABLE IF NOT EXISTS master_data (name TEXT PRIMARY KEY, payload TEXT NOT NULL)')
            c.execute('CREATE TABLE IF NOT EXISTS master_history (id INTEGER PRIMARY KEY, name TEXT, old_payload TEXT, new_payload TEXT, user_id INTEGER, created TEXT DEFAULT CURRENT_TIMESTAMP)')
            c.execute('INSERT INTO master_history(name,old_payload,new_payload,user_id) VALUES (?,?,?,?)',(name,json.dumps(original),json.dumps(rows),user['id']))
            c.execute('INSERT INTO master_data VALUES (?,?) ON CONFLICT(name) DO UPDATE SET payload=excluded.payload',(name,json.dumps(rows)))
        st.success('Dataset saved to SQLite.')
