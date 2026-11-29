import unittest
from worker_candidate import claim,finish,ensure
from transport_candidate import get_status,round_send
from test_adapter_fixture import item,packet
from adapter_fixture import admit,after_commit_ack

class Worker(unittest.TestCase):
    def setUp(self):
        import sqlite3
        from adapter_fixture import SCHEMA
        from transport_candidate import OUT
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript(SCHEMA+OUT)
        ensure(self.db)
    def push(self, mid, when):
        admit(self.db,packet([item(mid,'text')],[mid]),'fixture-owner',when)
        after_commit_ack(self.db,'COMMIT_OK')
    def test_burst_and_no_credentials(self):
        self.push(22,1); self.push(23,2); self.push(24,25)
        lease=claim(self.db,26)
        self.assertEqual([x['id'] for x in lease['messages']],['22','23'])
        self.assertNotIn('fixture-only',repr(lease))
        self.assertEqual(claim(self.db,26)['status'],'busy')
        args=lease['batch_id'],lease['token']
        self.assertEqual(finish(self.db,*args,'one answer',27),'enqueued')
        self.assertEqual(finish(self.db,*args,'one answer',155),'duplicate')
        self.assertEqual(finish(self.db,*args,'changed',155),'conflict')
        seen=[]
        def tx(key,mid,body,ctx):
            seen.append((key,mid))
            return 'sent'
        self.assertEqual(round_send(self.db,tx),'sent')
        self.assertEqual(seen,[('reply:22','23')])
        self.assertEqual(get_status(self.db)['inbox'],{'coalesced':1,'done':1,'pending':1})
    def test_expired_cannot_write_after_takeover(self):
        self.push(22,1)
        old=claim(self.db,5)
        self.assertEqual(finish(self.db,old['batch_id'],old['token'],'late',125),'lease_lost')
        new=claim(self.db,125)
        self.assertEqual(finish(self.db,old['batch_id'],old['token'],'late',126),'lease_lost')
        self.assertEqual(finish(self.db,new['batch_id'],new['token'],'one',126),'enqueued')
