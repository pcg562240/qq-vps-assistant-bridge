"""Offline candidate for existing MUSE scheduled WeChat pushes."""
from cutover_candidate import proactive_key
from send_candidate import reply_once

SCHEMA="""CREATE TABLE IF NOT EXISTS scheduled_out(
 k TEXT PRIMARY KEY, body TEXT NOT NULL, occurrence INTEGER NOT NULL,
 expires INTEGER NOT NULL, status TEXT NOT NULL
);"""

def enqueue(db,kind,occurrence,text,now,no_before):
    if type(text) is not str or not 0<len(text)<=8000 or not text.strip() or text.strip().startswith('--'):
        return 'denied'
    key=proactive_key(kind,occurrence,now,no_before=no_before)
    if not key: return 'not_current'
    with db:
        db.execute('BEGIN IMMEDIATE')
        old=db.execute('SELECT body FROM scheduled_out WHERE k=?',(key,)).fetchone()
        if old: return 'duplicate' if old[0]==text else 'conflict'
        db.execute('INSERT INTO scheduled_out VALUES(?,?,?,?,?)',(key,text,occurrence,occurrence+600,'pending'))
    return 'enqueued'

def recover(db):
    with db: db.execute("UPDATE scheduled_out SET status='needs_check' WHERE status='sending'")

def dispatch(db,client,owner,now):
    with db:
        db.execute('BEGIN IMMEDIATE')
        db.execute("UPDATE scheduled_out SET status='expired' WHERE status='pending' AND expires<=?",(now,))
        r=db.execute("SELECT k,body FROM scheduled_out WHERE status='pending' ORDER BY occurrence LIMIT 1").fetchone()
        if not r: return 'idle'
        db.execute("UPDATE scheduled_out SET status='sending' WHERE k=?",(r[0],))
    try:
        ctx=(client.load_contacts().get(owner) or {}).get('context_token')
        outcome=reply_once(client,owner,r[0],r[1],ctx)
    except Exception:
        outcome='needs_check'
    with db: db.execute("UPDATE scheduled_out SET status=? WHERE k=? AND status='sending'",(outcome,r[0]))
    return outcome
