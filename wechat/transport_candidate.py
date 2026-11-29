"""Uninstalled iLink worker core; disabled unless a separate gate is supplied."""
import json, os, sqlite3, sys, time
from pathlib import Path
import subprocess
from adapter_fixture import SCHEMA,admit,after_commit_ack
import media_candidate,proactive_candidate

OUT="""CREATE TABLE IF NOT EXISTS outbound(
 k TEXT PRIMARY KEY, mid TEXT REFERENCES inbox(id),
 body TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
 created INTEGER NOT NULL
);"""
def connect(path):
    db=sqlite3.connect(path,timeout=5)
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('PRAGMA foreign_keys=ON')
    db.executescript(SCHEMA+OUT+media_candidate.SCHEMA+proactive_candidate.SCHEMA)
    return db

def enabled(gate):
    try:
        s=gate.lstat()
        return s.st_uid==0 and not s.st_mode&0o022 and not gate.is_symlink() and s.st_size==8 and gate.read_bytes()==b'enabled\n'
    except OSError:
        return False

def round_poll(db, upstream, owner, now, media_root=None):
    row=db.execute('SELECT payload FROM upstream_commit WHERE singleton=1').fetchone()
    if not row:
        status, body=upstream('poll', b'')
        if status!=0:
            return 'poll_unavailable'
        try:
            admit(db,body,owner,now,media_root)
        except (ValueError, TypeError, RecursionError, sqlite3.Error):
            return 'invalid_or_unstored_batch'
        row=db.execute('SELECT payload FROM upstream_commit WHERE singleton=1').fetchone()
    status, body=upstream('commit', row[0].encode())
    if status!=0 or not after_commit_ack(db, body.decode('ascii',errors='replace').strip()):
        return 'commit_unavailable'
    return 'ok'

def enqueue(db, key, mid, text, now):
    if type(text) is not str or not 0<len(text)<=8000 or not text.strip():
        return 'denied'
    with db:
        db.execute('BEGIN IMMEDIATE')
        row=db.execute('SELECT mid,body FROM outbound WHERE k=?',(key,)).fetchone()
        if row: return 'duplicate' if row==(mid,text) else 'conflict'
        if not db.execute("SELECT 1 FROM inbox WHERE id=? AND status='pending'",(mid,)).fetchone():
            return 'not_pending'
        db.execute('INSERT INTO outbound(k,mid,body,created) VALUES(?,?,?,?)',(key,mid,text,now))
        db.execute("UPDATE inbox SET status='queued' WHERE id=?",(mid,))
    return 'enqueued'

def recover(db):
    with db:
        db.execute("UPDATE outbound SET status='needs_check' WHERE status='sending'")

def round_send(db, transmit):
    with db:
        db.execute('BEGIN IMMEDIATE')
        row=db.execute("""SELECT o.k,o.mid,o.body,i.context FROM outbound o JOIN inbox i ON i.id=o.mid
                          WHERE o.status='pending' ORDER BY o.created,o.k LIMIT 1""").fetchone()
        if not row: return 'idle'
        db.execute("UPDATE outbound SET status='sending' WHERE k=?",(row[0],))
    # A stale or interrupted transmission is never silently requeued.
    try:
        status=transmit(*row)
    except Exception:
        status='needs_check'
    if status not in {'sent','failed','needs_check'}:
        status='needs_check'
    with db:
        db.execute("UPDATE outbound SET status=? WHERE k=? AND status='sending'",(status,row[0]))
        if status=='sent':
            db.execute("UPDATE inbox SET status='done' WHERE id=? AND status='queued'",(row[1],))
    return status

def get_status(db):
    return {
        'waiting_commit':bool(db.execute('SELECT 1 FROM upstream_commit').fetchone()),
        'inbox':dict(db.execute('SELECT status,count(*) FROM inbox GROUP BY status')),
        'outbound':dict(db.execute('SELECT status,count(*) FROM outbound GROUP BY status')),
    }

def invoke(executable, state, verb, payload):
    """Keep every upstream payload private. No real endpoint call in tests."""
    if verb not in {'poll','commit'}:
        return 64,b''
    env={'PATH':'/usr/bin:/bin','ILINK_DATA_DIR':str(state),'LANG':'C.UTF-8'}
    try:
        guard=Path(__file__).with_name('guarded_upstream_candidate.py')
        result=subprocess.run([sys.executable,'-I','-B',str(guard),str(executable),verb],
            input=payload,stderr=subprocess.DEVNULL,stdout=subprocess.PIPE,
            timeout=60,env=env)
    except (OSError,subprocess.TimeoutExpired):
        return 70,b''
    if len(result.stdout)>2_000_000:
        return 70,b''
    return result.returncode,result.stdout
