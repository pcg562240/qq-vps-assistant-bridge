"""Offline hard exits at two durable boundaries, only synthetic data."""
import sqlite3
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from queue_fixture import SCHEMA

class HardExit(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.db=Path(t.name)/'fake.db'
        with sqlite3.connect(self.db) as c:
            c.executescript(SCHEMA)

    def stop(self, code):
        p=subprocess.run([sys.executable,'-c',code,str(self.db)],timeout=5,capture_output=True)
        self.assertEqual(p.returncode,42,p.stderr.decode())

    def test_poll_commit_before_worker(self):
        self.stop("""
import os,sqlite3,sys
from queue_fixture import accept
with sqlite3.connect(sys.argv[1]) as db:
    assert accept(db,'initial','next',[('fake-mid','fake-owner','fake payload')])
os._exit(42)
""")
        from queue_fixture import accept
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("select cursor from poller_state").fetchone()[0],'next')
            self.assertEqual(db.execute("select count(*) from inbound").fetchone()[0],1)
            self.assertFalse(accept(db,'initial','next',[('fake-mid','fake-owner','fake payload')]))
            self.assertEqual(db.execute("select count(*) from inbound").fetchone()[0],1)

    def test_send_without_receipt(self):
        self.stop("""
import os,sqlite3,sys
with sqlite3.connect(sys.argv[1]) as db:
    db.execute("insert into outbox values('synthetic-send','sending')")
os._exit(42)
""")
        with sqlite3.connect(self.db) as db:
            db.execute("update outbox set status='needs_check' where status='sending'")
            db.execute("insert into outbox values('synthetic-send','pending') on conflict(k) do nothing")
            self.assertEqual(db.execute("select status from outbox").fetchall(),[('needs_check',)])
            self.assertEqual(db.execute("select count(*) from outbox where status='pending'").fetchone()[0],0)
