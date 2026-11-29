"""Narrow MUSE-side queue operations; no provider token, recipient or path in output."""
import json,hashlib,secrets,sqlite3,time

SCHEMA="""CREATE TABLE IF NOT EXISTS lease(
 k TEXT PRIMARY KEY, mids TEXT NOT NULL, digest TEXT NOT NULL, until INTEGER NOT NULL,
 receipt TEXT, completed INTEGER
);"""
QUIET=3
MAX_BURST=20

def ensure(db):
    db.executescript(SCHEMA)

def claim(db, now):
    with db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT 1 FROM lease WHERE completed IS NULL AND until>?',(now,)).fetchone():
            return {'status':'busy'}
        entries=db.execute("SELECT id,items,created FROM inbox WHERE status='pending' ORDER BY created,rowid LIMIT ?",(MAX_BURST,)).fetchall()
        if not entries: return {'status':'not_pending'}
        group=[entries[0]]
        for row in entries[1:]:
            if row[2]-group[-1][2]>QUIET or row[2]-group[0][2]>12:
                break
            group.append(row)
        quiet=now-group[-1][2]>=QUIET or now-group[0][2]>=12
        if not quiet and len(group)==len(entries)<MAX_BURST:
            return {'status':'not_pending'}
        mids=json.dumps([r[0] for r in group],separators=(',',':'))
        old=db.execute('SELECT mids FROM lease WHERE k=?',(group[0][0],)).fetchone()
        if old and json.loads(old[0])!=json.loads(mids):
            # An expired batch gets the exact original envelope on restart.
            wanted=json.loads(old[0])
            active={r[0]:r for r in entries}
            if any(mid not in active for mid in wanted):
                return {'status':'needs_check'}
            group=[active[mid] for mid in wanted]
            mids=old[0]
        key=group[0][0]
        token=secrets.token_hex(24)
        digest=hashlib.sha256(token.encode()).hexdigest()
        db.execute("INSERT INTO lease(k,mids,digest,until) VALUES(?,?,?,?) ON CONFLICT(k) DO UPDATE SET digest=excluded.digest,until=excluded.until WHERE lease.completed IS NULL",
                   (key,mids,digest,now+120))
        return {'status':'acquired','batch_id':key,'token':token,'messages':[{'id':mid,'items':json.loads(items)} for mid,items,_ in group]}

def finish(db,key,token,text,now):
    if type(key) is not str or not 0<len(key)<=256 or type(token) is not str or len(token)!=48 or type(text) is not str or len(text)>8000 or not text.strip():
        return 'denied'
    digest=hashlib.sha256(token.encode()).hexdigest()
    fingerprint=hashlib.sha256(text.encode()).hexdigest()
    with db:
        db.execute('BEGIN IMMEDIATE')
        r=db.execute('SELECT mids,digest,until,receipt,completed FROM lease WHERE k=?',(key,)).fetchone()
        if not r or not secrets.compare_digest(digest,r[1]):
            return 'lease_lost'
        if r[4] is not None:
            return 'duplicate' if secrets.compare_digest(fingerprint,r[3]) else 'conflict'
        if now>=r[2]:
            return 'lease_lost'
        mids=json.loads(r[0])
        for mid in mids:
            if not db.execute("SELECT 1 FROM inbox WHERE id=? AND status='pending'",(mid,)).fetchone():
                return 'not_pending'
        # Send against the newest context, maintain stable idempotency on
        # the first inbound id, and mark other burst entries as coalesced.
        db.execute('INSERT INTO outbound(k,mid,body,created) VALUES(?,?,?,?)',('reply:'+key,mids[-1],text,now))
        db.executemany("UPDATE inbox SET status=? WHERE id=?",
                        [('coalesced' if mid!=mids[-1] else 'queued',mid) for mid in mids])
        db.execute('UPDATE lease SET receipt=?,completed=? WHERE k=?',(fingerprint,now,key))
        return 'enqueued'
