from auth import connect
from pathlib import Path
import sqlite3, datetime

def upgrade():
    backup=Path('backups')/('corrections_'+datetime.datetime.now().strftime('%Y%m%d_%H%M%S')+'.db')
    backup.parent.mkdir(exist_ok=True)
    from storage import open_db
    with connect() as c, open_db(backup) as b: c.backup(b)
    with connect() as c:
        c.execute('BEGIN IMMEDIATE')
        sql=c.execute("SELECT sql FROM sqlite_master WHERE name='approval_history'").fetchone()[0]
        if "'Returned'" not in sql:
            c.execute('ALTER TABLE approval_history RENAME TO approval_history_old')
            c.execute(sql.replace("'Published'", "'Published', 'Returned'"))
            c.execute('INSERT INTO approval_history SELECT * FROM approval_history_old')
            c.execute('DROP TABLE approval_history_old')
        c.execute("UPDATE users SET full_name='Administrator' WHERE username='admin' AND role='admin' AND full_name='HOD'")
    print('Upgrade complete; backup:',backup)
if __name__=='__main__': upgrade()
