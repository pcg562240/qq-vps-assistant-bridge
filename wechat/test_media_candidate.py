import base64,os,sqlite3,tempfile,unittest
from pathlib import Path
from worker_candidate import ensure,claim
from adapter_fixture import SCHEMA
from media_candidate import SCHEMA as MEDIA,read,normalize,MAX_CHUNK

class Test(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name)
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript(SCHEMA+MEDIA)
        ensure(self.db)
        with self.db:
            self.db.execute("INSERT INTO inbox(id,items,context,created) VALUES('x','[]','fake-token',1)")
        l=claim(self.db,10)
        self.request=dict(batch_id='x',msg_id='x',token=l['token'],slot=0,offset=0)
    def test_chunks_and_claim_expiry(self):
        d=b'x'*(MAX_CHUNK+5)
        p=self.root/'123456_a1b2c3.jpg';p.write_bytes(d);p.chmod(0o600)
        with self.db:self.db.execute("INSERT INTO media_ref VALUES('x',0,?)",(p.name,))
        r=read(self.db,self.root,self.request,lambda:11)
        self.assertEqual(base64.b64decode(r['data']),d[:-5])
        self.assertFalse(r['end'])
        self.assertTrue(read(self.db,self.root,dict(self.request,offset=MAX_CHUNK),lambda:11)['end'])
        self.assertEqual(read(self.db,self.root,self.request,lambda:130)['status'],'lease_lost')
    def test_reject_path_and_symlink(self):
        self.assertIsNone(normalize(self.root,'/etc/passwd'))
        p=self.root/'123456_a1b2c3.jpg';p.symlink_to('/etc/passwd')
        with self.db:self.db.execute("INSERT INTO media_ref VALUES('x',0,?)",(p.name,))
        self.assertEqual(read(self.db,self.root,self.request,lambda:11)['status'],'unavailable')
