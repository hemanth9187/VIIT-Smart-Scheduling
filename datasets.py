import json, os
from storage import ROOT
INPUTS=['Settings','Academic_Phases','Holidays','Events','Sections','Faculty','Subjects','Rooms','Exam_Sessions','Leave','Exam_Students','Exam_Rooms','Workload_Norms']
def load_data():
    if os.getenv('GOOGLE_SHEET_ID'):
        import gspread
        book=gspread.service_account(filename=os.environ['GOOGLE_SERVICE_ACCOUNT_FILE']).open_by_key(os.environ['GOOGLE_SHEET_ID'])
        return {name:book.worksheet(name).get_all_records(numericise_ignore=['all']) for name in INPUTS}
    data=json.loads((ROOT/'data'/'sample_data.json').read_text(encoding='utf-8'))
    from storage import DB_PATH, open_db
    if DB_PATH.exists():
        with open_db(DB_PATH) as c:
            if c.execute("SELECT 1 FROM sqlite_master WHERE name='master_data'").fetchone():
                for name,payload in c.execute('SELECT name,payload FROM master_data'):
                    if name in INPUTS: data[name]=json.loads(payload)
    return data
