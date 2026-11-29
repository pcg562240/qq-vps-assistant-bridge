import datetime,sqlite3,unittest
from cutover_candidate import TZ
from proactive_candidate import SCHEMA,enqueue,recover,dispatch
from test_send_candidate import Fake

class Test(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:');self.addCleanup(self.db.close)
        self.db.executescript(SCHEMA)
        self.slot=int(datetime.datetime(2026,11,29,9,49,tzinfo=TZ).timestamp())
    def test_no_old_send_or_backfill(self):
        t=self.slot
        self.assertEqual(enqueue(self.db,'daily_gold',t,'report',t+5,t+1),'not_current')
        self.assertEqual(enqueue(self.db,'daily_gold',t,'report',t+5,t-5),'enqueued')
        self.assertEqual(enqueue(self.db,'daily_gold',t+1,'report',t+5,t-5),'duplicate')
        f=Fake({'message_id':'mock-id'});f.load_contacts=lambda:{'owner':{'context_token':'fake'}}
        self.assertEqual(dispatch(self.db,f,'owner',t+600),'idle')
        self.assertEqual(f.calls,0)
    def test_missing_context_or_unknown_do_not_retry(self):
        t=self.slot
        self.assertEqual(enqueue(self.db,'gold_threshold',t,'notice',t,t),'enqueued')
        f=Fake(TimeoutError());f.load_contacts=lambda:{'owner':{'context_token':'fake'}}
        self.assertEqual(dispatch(self.db,f,'owner',t+10),'needs_check')
        self.assertEqual(enqueue(self.db,'gold_threshold',t,'notice',t+10,t),'duplicate')
        recover(self.db)
        self.assertEqual(dispatch(self.db,f,'owner',t+12),'idle')
        self.assertEqual(f.calls,1)
