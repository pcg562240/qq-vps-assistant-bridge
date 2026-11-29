import hashlib,unittest
from pairing_candidate import qr_parse,scan_once,owner_once
from test_cutover_candidate import ev
class Fake:
    def __init__(self):
        self.state={}; self.owner=set(); self.response={}; self.calls=0
    def api(self,*a,**k):
        self.calls+=1
        return self.response
    def load_session(self): return dict(self.state)
    def save_session(self,x): self.state=x
    def load_owner_ids(self): return self.owner
    def save_owner(self,owner): self.owner.add(owner)
class Test(unittest.TestCase):
    def test_login_and_owner_binding_are_separate(self):
        f=Fake()
        f.response={'status':'confirmed','bot_token':'fixture-token'}
        self.assertEqual(scan_once(f,'token',30,lambda:1),'logged_in')
        self.assertEqual(f.owner,set())
        code='fixture-random-challenge'
        d=hashlib.sha256(code.encode()).hexdigest()
        f.response={'get_updates_buf':'one','msgs':[ev('other','first')]}
        self.assertEqual(owner_once(f,d,30,lambda:2),'waiting_for_owner')
        f.response={'get_updates_buf':'two','msgs':[ev('owner',code)]}
        self.assertEqual(owner_once(f,d,30,lambda:3),'owner_verified')
        self.assertEqual(f.state['cursor'],'two')
        self.assertEqual(f.owner,{'owner'})
        self.assertEqual(owner_once(f,d,30,lambda:4),'already_bound')
    def test_url_and_expiry(self):
        with self.assertRaises(ValueError):qr_parse(dict(qrcode='fake',qrcode_img_content='https://weixin.qq.com.bad/x'))
        f=Fake()
        self.assertEqual(scan_once(f,'token',1,lambda:1),'expired')
        self.assertEqual(f.calls,0)
