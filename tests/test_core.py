import base64, concurrent.futures, io, json, os, sqlite3, sys, tempfile, threading, time, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"muse"),str(ROOT/"scripts")]
import entry, generation, pair, dot_config
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

BASE="""
CREATE TABLE inbound(msg_id text primary key,scene text,openid text,content text,received_at real,status text);
CREATE TABLE outbox(id integer primary key,msg_id text unique,scene text,openid text,text text,status text,created_at real,updated_at real);
"""
class TestIntegration(unittest.TestCase):
    def setUp(self):
        p=tempfile.TemporaryDirectory()
        self.addCleanup(p.cleanup)
        self.p=Path(p.name)
        self.q=self.p/"queue"; self.q.mkdir(); self.config=self.p/"bridge-config"; self.config.mkdir(); (self.config/"enabled").touch()
        (self.config/"owner.json").write_text('{"user_openid":"fake-owner"}')
        self.db=sqlite3.connect(self.q/"bridge.db")
        self.addCleanup(self.db.close)
        self.db.executescript(BASE+generation.SCHEMA)
        self.db.executemany("INSERT INTO inbound VALUES(?,?,?,?,?,?)",[("M","c2c","fake-owner","demo",time.time(),"pending"),("N","c2c","other-owner","private",time.time(),"pending")])
        self.db.commit()
    def send(self,cmd,data=None):
        return entry.main(self.p,cmd,io.BytesIO(b"" if data is None else json.dumps(data).encode()))
    def test_watch_and_bound_owner(self):
        assert self.send("bash")[0]==64
        assert [x['msg_id'] for x in self.send("list_pending")[1]]==["M"]
        r=self.send("wait_pending")[1]
        assert set(r)=={"msg_id","received_at","status"} and r["msg_id"]=="M"
        assert self.send("claim_reply",{"msg_id":"N"})==(0,{"status":"not_pending"})
    def test_parallel_triggers_and_ack_replay(self):
        bar=threading.Barrier(2)
        def go(_): bar.wait(); return self.send("claim_reply",{"msg_id":"M"})[1]
        with concurrent.futures.ThreadPoolExecutor(2) as ex: two=list(ex.map(go,range(2)))
        self.assertCountEqual([x["status"] for x in two],["acquired","busy"])
        token=next(x["token"] for x in two if x["status"]=="acquired")
        data={"msg_id":"M","token":token,"text":"fake response"}
        self.assertEqual(self.send("finish_reply",data),(0,{"status":"enqueued","row_id":1}))
        self.db.execute("UPDATE reply_lease SET expires_at=0");self.db.commit()
        self.assertEqual(self.send("finish_reply",data),(0,{"status":"duplicate","row_id":1}))
        self.assertEqual(self.send("claim_reply",{"msg_id":"M"}),(0,{"status":"not_pending"}))
        self.assertEqual(self.db.execute("SELECT count(*) FROM outbox").fetchone(),(1,))
    def test_crash_fallback(self):
        _,a=self.send("claim_reply",{"msg_id":"M"})
        self.db.execute("UPDATE reply_lease SET expires_at=0");self.db.commit()
        _,b=self.send("claim_reply",{"msg_id":"M"})
        self.assertNotEqual(a["token"],b["token"])
        self.assertEqual(self.send("finish_reply",{"msg_id":"M","token":a["token"],"text":"old"}),(68,{"status":"lease_lost"}))
        self.assertEqual(self.send("finish_reply",{"msg_id":"M","token":b["token"],"text":"new"}),(0,{"status":"enqueued","row_id":1}))
    def test_pair_simulated_encrypted_qr(self):
        secret="fake-secret-not-real"
        key=None;n=bytes(12); seen=[]
        def fake(route,body):
            nonlocal key
            if route=="create_bind_task":
                key=base64.b64decode(body["key"])
                return {"task_id":"synthetic123"}
            assert body=={"task_id":"synthetic123"}
            return {"data":{"status":2,"bot_appid":"123456","user_openid":"fake-owner",
                "bot_encrypt_secret":base64.b64encode(n+AESGCM(key).encrypt(n,secret.encode(),None)).decode()}}
        def emit(text,**kw):
            d=json.loads(text);seen.append(d["status"]);self.assertTrue(Path(d["qr_file"]).is_file())
            self.assertNotIn(secret,text)
        self.assertEqual(pair.pair(self.p,api=fake,emit=emit),"bound")
        self.assertEqual(seen,["scan_required"])
        self.assertEqual(json.loads((self.p/"binding.json").read_text())["client_secret"],secret)
        self.assertEqual((self.p/"binding.json").stat().st_mode&0o777,0o600)
        self.assertFalse((self.p/"qr.png").exists())
        self.assertEqual(pair.pair(self.p,api=self.fail),"already_bound")
    def test_dot_private_config(self):
        c=dot_config.configuration(self.p,"18787","18789","tunnel_"+"0"*32,"org-TEST00000","connectors.api.openai.com","123456")
        self.assertIn("HOST=127.0.0.1",c["qq.env"])
        self.assertIn("url: http://127.0.0.1:18789/mcp",c["tunnel/profile.yaml"])
        self.assertIn("api_key: file:",c["tunnel/profile.yaml"])
        with self.assertRaises(ValueError): dot_config.configuration(self.p,"18787","18787","tunnel_"+"0"*32,"org-TEST00000","not-a-url","123456")
if __name__=="__main__": unittest.main()
