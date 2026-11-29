import datetime as dt
import hashlib,unittest
from cutover_candidate import bind_candidate,proactive_key,TZ

def ev(user,text):
    return {'message_type':1,'from_user_id':user,'item_list':[{'type':1,'text_item':{'text':text}}]}

class Test(unittest.TestCase):
    def test_binding_not_first_message(self):
        code='synthetic-90afced034c5'
        h=hashlib.sha256(code.encode()).hexdigest()
        self.assertEqual(bind_candidate([ev('other','hello'),ev('owner',code)],h,10,25),'owner')
        self.assertIsNone(bind_candidate([ev('owner',code)],h,25,25))
        self.assertIsNone(bind_candidate([ev('other',code),ev('owner',code)],h,10,25))
    def test_no_backfill_and_event_specific_dedup(self):
        t=int(dt.datetime(2026,11,29,9,49,tzinfo=TZ).timestamp())
        self.assertEqual(proactive_key('daily_gold',t,t+60,no_before=t-1),'daily_gold:2026-11-29')
        self.assertIsNone(proactive_key('daily_gold',t,t+60,no_before=t+1))
        self.assertIsNone(proactive_key('daily_gold',t,t+601,no_before=t-1))
        self.assertIsNone(proactive_key('daily_gold',t+10,t+9,no_before=t-1))
        self.assertNotEqual(proactive_key('gold_threshold',t,t+60,no_before=t-1),
                            proactive_key('gold_threshold',t+34,t+60,no_before=t-1))
