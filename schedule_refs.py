
from storage import Store

PREFIXES = {
    "calendar": "CAL",
    "timetable": "TT",
    "seating": "SEAT",
    "roster": "INV",
    "workload": "WL"
}

def reference_map(store=None):
    store = store or Store()

    with store.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS schedule_references (
                draft_id TEXT PRIMARY KEY,
                reference TEXT UNIQUE NOT NULL,
                module TEXT NOT NULL,
                sequence INTEGER NOT NULL,
                UNIQUE(module, sequence)
            )
        """)

        counts = {
            r["module"]: r["maximum"]
            for r in conn.execute("""
                SELECT module, MAX(sequence) AS maximum
                FROM schedule_references GROUP BY module
            """)
        }

        records = conn.execute("""
            SELECT d.id, d.module FROM drafts d
            LEFT JOIN schedule_references s
            ON s.draft_id=d.id
            WHERE s.draft_id IS NULL
            ORDER BY d.rowid
        """).fetchall()

        for r in records:
            module = r["module"]
            number = counts.get(module, 0) + 1
            counts[module] = number

            ref = f"{PREFIXES.get(module, module.upper())}-{number:03d}"

            conn.execute("""
                INSERT INTO schedule_references
                (draft_id, reference, module, sequence)
                VALUES (?, ?, ?, ?)
            """, (r["id"], ref, module, number))

        return {
            r["draft_id"]: r["reference"]
            for r in conn.execute(
                "SELECT draft_id, reference FROM schedule_references"
            )
        }

def resolve_reference(value, store=None):
    value = value.strip()
    refs = reference_map(store)

    if value in refs:
        return value

    for ident, ref in refs.items():
        if ref.upper() == value.upper():
            return ident

    raise ValueError("Unknown schedule reference.")
