import tempfile,unittest,time
from pathlib import Path
from test_adapter_fixture import item,packet
from test_send_candidate import Fake
from transport_candidate import connect,round_poll,round_send
from send_candidate import reply_once
from worker_candidate import ensure
from rpc_candidate import handler

class Test(unittest.TestCase):
    def test_media_and_text_in_one_reply(self):
        with tempfile.TemporaryDirectory() as d, connect(':memory:') as db:
            root=Path(d); ensure(db)
            photo=root/'123456_abc123.jpg'
            photo.write_bytes(b'mock-only');photo.chmod(0o600)
            a=item(5,'a caption'); b=item(5,'','image'); b['media_path']=str(photo)
            c=item(6,'next message in same burst')
            now=int(time.time())
            def fake(verb,_):
                return (0,packet([a,b,c],[5,6])) if verb=='poll' else (0,b'COMMIT_OK')
            self.assertEqual(round_poll(db,fake,'fixture-owner',now-4,root),'ok')
            l=handler(db,'claim_reply',{},now,media_root=root)
            self.assertEqual([p['id'] for p in l['messages']],['5','6'])
            r={'batch_id':l['batch_id'],'token':l['token']}
            ans=handler(db,'read_media',dict(r,msg_id='5',slot=1,offset=0),now,media_root=root)
            self.assertTrue(ans['end'])
            self.assertEqual(handler(db,'read_media',dict(r,msg_id='6',slot=1,offset=0),now,media_root=root)['status'],'unavailable')
            self.assertEqual(handler(db,'finish_reply',dict(r,text='one combined answer'),now)['status'],'enqueued')
            f=Fake({'message_id':'mock'})
            self.assertEqual(round_send(db,lambda k,m,t,c:reply_once(f,'fixture-owner',k,t,c)),'sent')
            self.assertEqual(round_send(db,lambda *a:self.fail('duplicated')),'idle')
            self.assertEqual(f.calls,1)
