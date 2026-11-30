import threading,tempfile,unittest,time
from pathlib import Path
from rpc_candidate import Server,driver
from transport_candidate import connect
from worker_candidate import ensure
from proactive_candidate import dispatch
from test_send_candidate import Fake
class Test(unittest.TestCase):
    def test_private_socket_dummy_state(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as d:
            p=str(Path(d)/'sock'); path=Path(d)/'fake.db'
            with connect(path) as db: ensure(db)
            with Server(p,lambda:connect(path),lambda:True) as s:
                t=threading.Thread(target=s.serve_forever)
                t.start()
                try:
                    self.assertEqual(driver(p,'status',{}),{'status':'ok','waiting_commit':False,'inbox':{},'outbound':{}})
                    self.assertEqual(driver(p,'id',{}),{'status':'denied'})
                    self.assertEqual(driver(p,'claim_reply',{}),{'status':'not_pending'})
                finally:
                    s.shutdown()
                    t.join()
    def test_proactive_socket_freshness_dedup_and_owner(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as d:
            p=str(Path(d)/'sock'); path=Path(d)/'fake.db'
            with connect(path) as db: ensure(db)
            with Server(p,lambda:connect(path),lambda:True,no_before=0) as s:
                t=threading.Thread(target=s.serve_forever)
                t.start()
                try:
                    now=int(time.time())-2
                    job={'kind':'server_check','occurrence':now,'text':'Fixture only'}
                    def send(**changes):
                        return driver(p,'enqueue_proactive',{**job,**changes})['status']
                    self.assertEqual(send(recipient='other'),'denied')
                    self.assertEqual(send(kind='bad:job'),'not_current')
                    self.assertEqual(send(occurrence=now-900),'not_current')
                    self.assertEqual(send(occurrence=now+900),'not_current')
                    self.assertEqual(send(),'enqueued')
                    self.assertEqual(send(),'duplicate')
                    self.assertEqual(send(text='Different'),'conflict')
                    self.assertEqual(send(kind='backup_check'),'enqueued')
                    class OwnerFixture(Fake):
                        def load_contacts(self):
                            return {'owner':{'context_token':'fake'}}

                        def _send_raw(self, recipient, *args, **kwargs):
                            if recipient!='owner':
                                raise AssertionError('recipient is not the bound owner')
                            return super()._send_raw(recipient,*args,**kwargs)

                    f=OwnerFixture({'message_id':'fixture'})
                    with connect(path) as db:
                        self.assertEqual(dispatch(db,f,'owner',now+3),'sent')
                        self.assertEqual(dispatch(db,f,'owner',now+3),'sent')
                        self.assertEqual(dispatch(db,f,'owner',now+3),'idle')
                    self.assertEqual(f.calls,2)
                finally:
                    s.shutdown()
                    t.join()
