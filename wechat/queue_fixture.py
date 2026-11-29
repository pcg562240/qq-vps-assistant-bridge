"""Offline-only WeChat migration state tests, using no provider code or real data."""
import sqlite3
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path

SCHEMA = """
CREATE TABLE poller_state(i INTEGER PRIMARY KEY CHECK(i=1),cursor TEXT);
INSERT INTO poller_state VALUES(1,'initial');
CREATE TABLE inbound(id TEXT PRIMARY KEY,owner TEXT NOT NULL,text TEXT NOT NULL);
CREATE TABLE outbox(k TEXT PRIMARY KEY, status TEXT NOT NULL CHECK(status IN('pending','sending','sent','needs_check')));
"""

def accept(c, old, new, events, *, fail=False):
    with c:
        if c.execute("UPDATE poller_state SET cursor=? WHERE i=1 AND cursor=?", (new,old)).rowcount!=1:
            return False
        for mid, owner, content in events:
            if owner=='fake-owner':
                c.execute("INSERT INTO inbound VALUES(?,?,?) ON CONFLICT(id) DO NOTHING",(mid,owner,content))
        if fail:
            raise RuntimeError('synthetic interruption')
    return True

class Test(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=sqlite3.connect(Path(self.tmp.name)/'fixture.db')
        self.addCleanup(self.db.close)
        self.db.executescript(SCHEMA)
    def cursor(self):
        return self.db.execute('select cursor from poller_state').fetchone()[0]
    def rows(self):
        return [x[0] for x in self.db.execute('select id from inbound order by id')]
    def test_commit_replay_and_owner(self):
        self.assertTrue(accept(self.db,'initial','c2',[('fake-1','fake-owner','fixture'),('fake-other','not-owner','skip')]))
        self.assertFalse(accept(self.db,'initial','late',[]))
        self.assertTrue(accept(self.db,'c2','c3',[('fake-1','fake-owner','fixture'),('fake-2','fake-owner','next')]))
        self.assertEqual(self.rows(),['fake-1','fake-2'])
        self.assertEqual(self.cursor(),'c3')
    def test_rollback_cursor_and_batch(self):
        with self.assertRaises(RuntimeError):
            accept(self.db,'initial','c2',[('fake-1','fake-owner','fixture')],fail=True)
        self.assertEqual((self.cursor(),self.rows()),('initial',[]))
        self.assertTrue(accept(self.db,'initial','c2',[('fake-1','fake-owner','fixture')]))
        self.assertEqual(self.rows(),['fake-1'])
    def test_unknown_send_and_scheduled_idempotency(self):
        with self.db:
            self.db.execute("insert into outbox values('fake-gold-date','sending')")
        with self.db:
            self.db.execute("update outbox set status='needs_check' where status='sending'")
            self.db.execute("insert into outbox values('fake-gold-date','pending') on conflict(k) do nothing")
        self.assertEqual(self.db.execute("select count(*) from outbox where status='pending'").fetchone()[0],0)
        self.assertEqual(self.db.execute("select count(*) from outbox where status='needs_check'").fetchone()[0],1)

if __name__=='__main__': unittest.main()
