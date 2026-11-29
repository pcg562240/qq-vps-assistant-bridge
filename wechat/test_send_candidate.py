import unittest
from send_candidate import reply_once
class Fake:
    def __init__(self,r): self.r,self.calls=r,0
    def load_session(self): return {'bot_token':'fake-only'}
    def _send_raw(self,*args,**kw):
        self.calls+=1
        if isinstance(self.r,Exception): raise self.r
        return self.r
class Send(unittest.TestCase):
    def test_no_blind_retry_or_fallback(self):
        for result,wanted in [({'code':0,'message_id':'42'},'sent'),
                              ({},'needs_check'),({'code':0},'needs_check'),
                              ({'code':-14},'failed'), (TimeoutError(),'needs_check')]:
            f=Fake(result)
            self.assertEqual(reply_once(f,'me','once','one reply','context'),wanted)
            self.assertEqual(f.calls,1)
    def test_invalid_cannot_send(self):
        f=Fake({})
        self.assertEqual(reply_once(f,'me','once','--key','context'),'failed')
        self.assertEqual(reply_once(f,'me','once','valid',''),'failed')
        self.assertEqual(f.calls,0)
