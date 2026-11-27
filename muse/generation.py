"""Isolated prototype: shared reply-generation lease and fenced enqueue."""
from contextlib import contextmanager
import secrets
import time

LEASE_SECONDS = 120
SCHEMA = """CREATE TABLE IF NOT EXISTS reply_lease(
    msg_id TEXT PRIMARY KEY REFERENCES inbound(msg_id),
    token TEXT NOT NULL, expires_at REAL NOT NULL
)"""

@contextmanager
def write(db):
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.execute("COMMIT")
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise

def claim(db, owner, msg_id, clock=time.time):
    if not owner or not isinstance(msg_id, str) or not 0 < len(msg_id) <= 256:
        return ("denied", None)
    with write(db):
        now = clock()
        row = db.execute("SELECT status,received_at FROM inbound WHERE msg_id=? AND scene='c2c' AND openid=?", (msg_id, owner)).fetchone()
        if not row or row[0] != "pending" or not 0 <= now-row[1] < 3600:
            return ("not_pending", None)
        token = secrets.token_urlsafe(24)
        changed = db.execute("""INSERT INTO reply_lease(msg_id,token,expires_at) VALUES(?,?,?)
            ON CONFLICT(msg_id) DO UPDATE SET token=excluded.token,expires_at=excluded.expires_at
            WHERE reply_lease.expires_at<=?""", (msg_id,token,now+LEASE_SECONDS,now)).rowcount
        return ("acquired", token) if changed else ("busy", None)

def finish(db, owner, msg_id, token, text, clock=time.time):
    if not owner or not isinstance(msg_id,str) or not 0<len(msg_id)<=256 or not isinstance(token,str) or not 0<len(token)<=64 or not isinstance(text,str) or not text.strip() or len(text.encode("utf-8"))>4096:
        return ("denied",None)
    with write(db):
        now=clock()
        row=db.execute("""SELECT i.status,i.received_at,l.token,l.expires_at FROM inbound i
            JOIN reply_lease l USING(msg_id) WHERE i.msg_id=? AND i.scene='c2c' AND i.openid=?""",(msg_id,owner)).fetchone()
        if not row or not secrets.compare_digest(token.encode(),row[2].encode()):
            return ("lease_lost",None)
        prior=db.execute("SELECT id,text FROM outbox WHERE msg_id=?",(msg_id,)).fetchone()
        if prior:
            return ("duplicate",prior[0]) if prior[1]==text else ("conflict",None)
        if row[0]!="pending" or now>=row[3] or not 0<=now-row[1]<3600:
            return ("lease_lost",None)
        out=db.execute("""INSERT INTO outbox(msg_id,scene,openid,text,status,created_at,updated_at)
            VALUES(?,'c2c',?,?,'pending',?,?)""",(msg_id,owner,text,now,now))
        db.execute("UPDATE inbound SET status='queued' WHERE msg_id=?",(msg_id,))
        return ("enqueued",out.lastrowid)
