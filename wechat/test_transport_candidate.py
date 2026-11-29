import unittest,tempfile
from pathlib import Path
from test_adapter_fixture import item,packet
from transport_candidate import connect,round_poll,enqueue,round_send,recover,get_status

class Test(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.p=Path(t.name)/'db'
        self.db=connect(self.p)
        self.addCleanup(self.db.close)
    def poll_ok(self):
        def driver(verb,_):
            return (0,packet([item(22,'hello'),item(22,'picture','image')],[22])) if verb=='poll' else (0,b'COMMIT_OK')
        self.assertEqual(round_poll(self.db,driver,'fixture-owner',1),'ok')
    def test_pending_handoff_survives_again(self):
        def stop(verb,_):
            return (0,packet([item(22,'hello')],[22])) if verb=='poll' else (1,b'FAIL')
        self.assertEqual(round_poll(self.db,stop,'fixture-owner',1),'commit_unavailable')
        called=[]
        def restart(verb,_):
            called.append(verb)
            return 0,b'COMMIT_OK'
        self.assertEqual(round_poll(self.db,restart,'fixture-owner',2),'ok')
        self.assertEqual(called,['commit'])
        self.assertEqual(get_status(self.db)['inbox'],{'pending':1})
    def test_unique_send(self):
        self.poll_ok()
        self.assertEqual(enqueue(self.db,'reply-22','22','synthetic',3),'enqueued')
        self.assertEqual(enqueue(self.db,'reply-22','22','synthetic',3),'duplicate')
        self.assertEqual(enqueue(self.db,'reply-22','22','different',3),'conflict')
        self.assertEqual(round_send(self.db,lambda *a:'sent'),'sent')
        self.assertEqual(round_send(self.db,lambda *a:self.fail('duplicate send')),'idle')
        self.assertEqual(get_status(self.db)['inbox'],{'done':1})
    def test_crash_after_send(self):
        self.poll_ok()
        self.assertEqual(enqueue(self.db,'reply-22','22','synthetic',4),'enqueued')
        def stop(*args): raise SystemExit
        with self.assertRaises(SystemExit): round_send(self.db,stop)
        with connect(self.p) as another:
            recover(another)
            self.assertEqual(get_status(another)['outbound'],{'needs_check':1})
            self.assertEqual(round_send(another,lambda *a:self.fail('blind replay')),'idle')
