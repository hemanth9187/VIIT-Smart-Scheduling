"""Immutable draft snapshots and transactional approval/publishing."""
import sqlite3, json, uuid
from pathlib import Path
ROOT = Path(__file__).resolve().parent
class Store:
    def __init__(self, path=ROOT/'data'/'viit.db'):
        self.path = path
        with self.connect() as c:
            c.execute('CREATE TABLE IF NOT EXISTS drafts (id TEXT PRIMARY KEY, module TEXT, status TEXT, payload TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP)')
            c.execute('CREATE TABLE IF NOT EXISTS finals (module TEXT PRIMARY KEY, draft_id TEXT REFERENCES drafts(id))')
    def connect(self):
        c=sqlite3.connect(self.path); c.row_factory=sqlite3.Row; return c
    def save(self,module,result):
        ident=uuid.uuid4().hex
        with self.connect() as c:
            c.execute('INSERT INTO drafts(id,module,status,payload) VALUES (?,?,?,?)',(ident,module,'Pending',json.dumps(result,default=str)))
        return ident
    def status(self):
        with self.connect() as c:
            return [dict(r) for r in c.execute('SELECT id,module,status,created FROM drafts ORDER BY created DESC')]
    def get(self,ident):
        with self.connect() as c:
            r=c.execute('SELECT * FROM drafts WHERE id=?',(ident,)).fetchone()
        if not r: raise ValueError('Unknown draft ID')
        return {**dict(r),'payload':json.loads(r['payload'])}
    def approve(self, ident):
        raise PermissionError("Use the authorized approval service.")
    def publish(self, ident):
        raise PermissionError("Use the authorized approval service.")
    def final(self,module):
        with self.connect() as c:
            r=c.execute('SELECT d.payload FROM finals f JOIN drafts d ON d.id=f.draft_id WHERE f.module=?',(module,)).fetchone()
        return json.loads(r[0]) if r else {}
