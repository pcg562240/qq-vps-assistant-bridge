import threading,tempfile,unittest,os
from pathlib import Path
from rpc_candidate import Server,driver
from transport_candidate import connect
from worker_candidate import ensure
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
